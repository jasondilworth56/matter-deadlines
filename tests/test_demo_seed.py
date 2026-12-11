import datetime
from io import StringIO

import pytest
from django.core.management import call_command
from pytest_django import Settings
from rest_framework.test import APIClient

from accounts.models import User
from deadlines.models import Deadline, Reminder
from deliveries.models import Delivery
from matters.models import Matter
from matters.services import MatterService

DEMO_PASSWORD = "test-demo-password"
PERSONAS = ["dev", "fiona", "martin", "priya", "tom"]


@pytest.fixture
def demo_mode(settings: Settings) -> None:
    """Turn demo mode on, with a known demo password."""
    settings.DEMO_MODE = True
    settings.DEMO_PASSWORD = DEMO_PASSWORD


def seed(*args: str) -> str:
    """Run the seed command and return what it printed."""
    output = StringIO()
    call_command("seed_demo", *args, stdout=output)
    return output.getvalue()


def test_the_seed_does_nothing_outside_demo_mode(db: None, settings: Settings) -> None:
    """Production mode gets no demo users and no demo data."""
    settings.DEMO_MODE = False

    output = seed()

    assert "Demo mode is off" in output
    assert not User.objects.exists()
    assert not Matter.objects.exists()


def test_the_bulk_seed_does_nothing_outside_demo_mode(db: None, settings: Settings) -> None:
    """The bulk rows are demo data too, so production mode gets none."""
    settings.DEMO_MODE = False

    seed("--bulk", "2")

    assert not Matter.objects.exists()


@pytest.mark.usefixtures("demo_mode")
def test_the_seed_creates_the_personas_and_the_christmas_scenario(db: None) -> None:
    """Fiona owns the London matter, and its New Year deadline rolls to Monday 4 Jan."""
    seed()

    assert sorted(User.objects.values_list("username", flat=True)) == PERSONAS
    matter = Matter.objects.get(reference="HF-2026-0142")
    roles = dict(matter.memberships.values_list("user__username", "role"))
    assert roles == {"fiona": "owner", "priya": "member", "tom": "member"}
    deadline = Deadline.objects.get(matter=matter)
    assert deadline.effective_date == datetime.date(2027, 1, 4)
    assert Reminder.objects.filter(deadline=deadline).count() == 9


@pytest.mark.usefixtures("demo_mode")
def test_the_seed_adds_an_edinburgh_matter_that_rolls_to_tuesday(db: None) -> None:
    """The same date on a Scottish matter skips the 2 January substitute day as well."""
    seed()

    deadline = Deadline.objects.get(matter__jurisdiction="scotland")
    assert deadline.effective_date == datetime.date(2027, 1, 5)


@pytest.mark.usefixtures("demo_mode")
def test_martin_and_dev_are_members_of_no_matter(db: None) -> None:
    """The audit and platform personas show the membership rule: they see no matters."""
    seed()

    assert not Matter.objects.filter(memberships__user__username__in=["martin", "dev"]).exists()


@pytest.mark.usefixtures("demo_mode")
def test_running_the_seed_twice_changes_nothing(db: None) -> None:
    """Each `compose up` runs the seed, so a second run must add no rows."""
    seed()
    counts = (User.objects.count(), Matter.objects.count(), Reminder.objects.count())

    output = seed()

    assert "already" in output
    assert (User.objects.count(), Matter.objects.count(), Reminder.objects.count()) == counts


@pytest.mark.usefixtures("demo_mode")
def test_a_persona_gets_a_token_with_the_demo_password(db: None) -> None:
    """The README's demo password gives a token for the Swagger Authorize button."""
    seed()

    response = APIClient().post(
        "/api/auth/token/", {"username": "priya", "password": DEMO_PASSWORD}, format="json"
    )

    assert response.status_code == 200
    token = response.json()["token"]
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
    assert client.get("/api/matters/").status_code == 200


@pytest.mark.usefixtures("demo_mode")
def test_a_wrong_password_gets_422(db: None) -> None:
    """Wrong credentials are a validation error, so the handler gives 422."""
    seed()

    response = APIClient().post(
        "/api/auth/token/", {"username": "priya", "password": "wrong"}, format="json"
    )

    assert response.status_code == 422


def test_the_token_endpoint_is_not_found_outside_demo_mode(db: None, settings: Settings) -> None:
    """Production mode has no password login on the API."""
    settings.DEMO_MODE = False

    response = APIClient().post(
        "/api/auth/token/", {"username": "priya", "password": "any"}, format="json"
    )

    assert response.status_code == 404


@pytest.mark.usefixtures("demo_mode")
def test_the_bulk_seed_adds_matters_deadlines_and_finished_deliveries(db: None) -> None:
    """The bulk rows give the query plans real volume, and none of them gets sent."""
    seed("--bulk", "2")

    bulk_matters = Matter.objects.filter(reference__startswith="BULK-")
    assert bulk_matters.count() == 2
    assert Deadline.objects.filter(matter__in=bulk_matters).count() == 10
    assert Delivery.objects.exists()
    assert not Delivery.objects.exclude(status="delivered").exists()


@pytest.mark.usefixtures("demo_mode")
def test_the_seed_keeps_a_matter_that_already_has_a_scenario_reference(
    db: None, priya: User
) -> None:
    """Data that someone made by hand stays as it is, and the seed still adds the personas."""
    MatterService.create_matter(
        owner=priya,
        reference="HF-2026-0142",
        title="Made in Swagger",
        jurisdiction="england-and-wales",
        member_ids=[],
    )

    seed()

    assert Matter.objects.get(reference="HF-2026-0142").title == "Made in Swagger"
    assert Matter.objects.filter(reference="HF-2026-0158").exists()
    assert User.objects.filter(username="fiona").exists()
