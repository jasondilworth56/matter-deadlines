import datetime
from typing import Any

import pytest
import responses
from django.core.management import call_command

from calendars.models import BankHoliday, Division
from calendars.services import BankHolidaySyncService

GOV_UK_URL = "https://www.gov.uk/bank-holidays.json"


def gov_uk_payload(*events: dict[str, Any]) -> dict[str, Any]:
    """Build a GOV.UK payload that gives each division the same events."""
    return {
        division.value: {"division": division.value, "events": list(events)}
        for division in Division
    }


def stored_holidays() -> list[tuple[str, datetime.date, str]]:
    """Return every stored holiday, so a test can compare the whole table."""
    return list(
        BankHoliday.objects.order_by("division", "date").values_list("division", "date", "title")
    )


@pytest.mark.django_db
def test_migrations_load_the_bundled_snapshot_for_each_division() -> None:
    """A fresh database already has the GOV.UK holidays, so no sync is needed to start."""
    assert BankHoliday.objects.get(division=Division.SCOTLAND, date="2027-01-04").title == (
        "2nd January"
    )
    for division in Division:
        assert BankHoliday.objects.filter(division=division, date="2027-01-01").exists()


@pytest.mark.django_db
@responses.activate
def test_sync_stores_new_holidays_once_when_it_runs_twice() -> None:
    """Two sync runs with the same payload create no duplicates."""
    responses.get(
        GOV_UK_URL,
        json=gov_uk_payload(
            {"title": "Coronation Day", "date": "2030-05-06", "notes": "", "bunting": True}
        ),
    )
    holidays_before = BankHoliday.objects.count()

    BankHolidaySyncService.sync_bank_holidays()
    BankHolidaySyncService.sync_bank_holidays()

    assert BankHoliday.objects.count() == holidays_before + len(Division)
    assert BankHoliday.objects.filter(date="2030-05-06", title="Coronation Day").count() == len(
        Division
    )


def payload_with_a_bad_date() -> dict[str, Any]:
    """A payload whose only event has a date that does not parse."""
    return gov_uk_payload({"title": "Bad day", "date": "not-a-date"})


def payload_without_northern_ireland() -> dict[str, Any]:
    """A valid payload, except that one division is missing."""
    payload = gov_uk_payload({"title": "Coronation Day", "date": "2030-05-06"})
    del payload[Division.NORTHERN_IRELAND.value]
    return payload


@pytest.mark.django_db
@responses.activate
@pytest.mark.parametrize("payload", [payload_with_a_bad_date(), payload_without_northern_ireland()])
def test_sync_with_a_malformed_payload_changes_nothing(payload: dict[str, Any]) -> None:
    """A payload with a bad date or a missing division keeps the last good data."""
    responses.get(GOV_UK_URL, json=payload)
    holidays_before = stored_holidays()

    BankHolidaySyncService.sync_bank_holidays()

    assert stored_holidays() == holidays_before


@pytest.mark.django_db
@responses.activate
def test_sync_during_a_gov_uk_outage_changes_nothing() -> None:
    """When GOV.UK keeps failing, the sync gives up and keeps the last good data."""
    responses.get(GOV_UK_URL, status=503)
    holidays_before = stored_holidays()

    BankHolidaySyncService.sync_bank_holidays()

    assert stored_holidays() == holidays_before
    assert len(responses.calls) > 1


@pytest.mark.django_db
@responses.activate
def test_sync_command_stores_the_gov_uk_holidays() -> None:
    """The startup command runs the same sync as the daily task."""
    responses.get(
        GOV_UK_URL,
        json=gov_uk_payload({"title": "Coronation Day", "date": "2030-05-06"}),
    )

    call_command("sync_bank_holidays")

    assert BankHoliday.objects.filter(date="2030-05-06").count() == len(Division)
