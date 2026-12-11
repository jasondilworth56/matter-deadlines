import logging
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .models import BankHoliday
from .serializers import GovUkBankHolidaysSerializer

logger = logging.getLogger(__name__)


class BankHolidaySyncService:
    """Keeps the BankHoliday table in step with GOV.UK."""

    SOURCE_URL = "https://www.gov.uk/bank-holidays.json"
    TIMEOUT_SECONDS = 10
    RETRY = Retry(
        total=2,
        backoff_factor=0.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )

    @classmethod
    def sync_bank_holidays(cls) -> None:
        """Fetch the GOV.UK holidays and upsert them. Any failure keeps the current data."""
        try:
            payload = cls._fetch_payload()
        except requests.RequestException as error:
            logger.warning("Bank-holiday sync stopped. GOV.UK did not answer: %s", error)
            return

        serializer = GovUkBankHolidaysSerializer(data=payload)
        if not serializer.is_valid():
            logger.warning(
                "Bank-holiday sync stopped. The GOV.UK payload is not valid: %s",
                serializer.errors,
            )
            return

        holidays = [
            BankHoliday(division=division, date=event["date"], title=event["title"])
            for division, calendar in serializer.validated_data.items()
            for event in calendar["events"]
        ]
        BankHoliday.objects.bulk_create(
            holidays,
            update_conflicts=True,
            unique_fields=["division", "date"],
            update_fields=["title"],
        )
        logger.info("Bank-holiday sync stored %d holidays.", len(holidays))

    @classmethod
    def _fetch_payload(cls) -> Any:
        """Get the GOV.UK JSON, with retries on server errors."""
        with requests.Session() as session:
            session.mount("https://", HTTPAdapter(max_retries=cls.RETRY))
            response = session.get(cls.SOURCE_URL, timeout=cls.TIMEOUT_SECONDS)
            response.raise_for_status()
            return response.json()
