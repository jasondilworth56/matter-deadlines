import uuid
from dataclasses import dataclass
from typing import Literal

import requests
from django.conf import settings

SendOutcome = Literal["accepted", "retry", "rejected"]


@dataclass(frozen=True)
class SendResult:
    """What one send attempt gave, sorted as the provider contract says to handle it."""

    outcome: SendOutcome
    message_id: str | None = None
    retry_after: int | None = None
    error: str = ""


class ProviderClient:
    """The HTTP client for the provider contract."""

    TIMEOUT_SECONDS = (5, 5)

    @classmethod
    def send_message(
        cls,
        *,
        idempotency_key: uuid.UUID,
        to: str,
        subject: str,
        body: str,
        client_reference: uuid.UUID,
    ) -> SendResult:
        """Send one message. A retry must give the same key, so the provider sends it once."""
        try:
            response = requests.post(
                f"{settings.PROVIDER_BASE_URL.rstrip('/')}/v1/messages",
                json={
                    "to": to,
                    "subject": subject,
                    "body": body,
                    "client_reference": str(client_reference),
                },
                headers={
                    "Authorization": f"Bearer {settings.PROVIDER_API_KEY}",
                    "Idempotency-Key": str(idempotency_key),
                },
                timeout=cls.TIMEOUT_SECONDS,
            )
        except (requests.Timeout, requests.ConnectionError) as error:
            return SendResult("retry", error=f"{type(error).__name__}: {error}")
        return cls._sort_response(response)

    @classmethod
    def _sort_response(cls, response: requests.Response) -> SendResult:
        """Sort a response into accepted, retry or rejected."""
        if response.ok:
            return SendResult("accepted", message_id=response.json()["id"])
        error = f"{response.status_code}: {response.text[:200]}"
        if response.status_code == 429 or response.status_code >= 500:
            return SendResult("retry", retry_after=cls._retry_after(response), error=error)
        return SendResult("rejected", error=error)

    @classmethod
    def _retry_after(cls, response: requests.Response) -> int | None:
        """Return the Retry-After header in seconds, or None if it is missing or a date."""
        value = response.headers.get("Retry-After", "")
        return int(value) if value.isdigit() else None
