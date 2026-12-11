import pytest
from rest_framework.test import APIClient

from accounts.models import User

NEXT_WORKING_DAY_URL = "/api/calendar/next-working-day/"


@pytest.fixture
def api_client() -> APIClient:
    """An API client signed in as a firm user."""
    client = APIClient()
    client.force_authenticate(User.objects.create_user(username="priya"))
    return client


@pytest.mark.django_db
def test_next_working_day_lists_the_days_it_skipped(api_client: APIClient) -> None:
    """New Year 2027 in Scotland rolls past the weekend and 2nd January to Tuesday 5 Jan."""
    response = api_client.get(
        NEXT_WORKING_DAY_URL, {"date": "2027-01-01", "jurisdiction": "scotland"}
    )

    assert response.status_code == 200
    assert response.json() == {
        "date": "2027-01-01",
        "jurisdiction": "scotland",
        "next_working_day": "2027-01-05",
        "skipped": [
            {"date": "2027-01-01", "reason": "bank_holiday", "holiday": "New Year’s Day"},
            {"date": "2027-01-02", "reason": "weekend"},
            {"date": "2027-01-03", "reason": "weekend"},
            {"date": "2027-01-04", "reason": "bank_holiday", "holiday": "2nd January"},
        ],
    }


@pytest.mark.django_db
def test_next_working_day_beyond_coverage_returns_422(api_client: APIClient) -> None:
    """A year with no bank-holiday data gets a 422, not a guess."""
    response = api_client.get(
        NEXT_WORKING_DAY_URL, {"date": "2040-06-01", "jurisdiction": "scotland"}
    )

    assert response.status_code == 422
    assert response["Content-Type"] == "application/problem+json"
    assert response.json()["detail"] == "No bank-holiday data for scotland in 2040."
