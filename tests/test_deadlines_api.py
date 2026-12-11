import datetime
from collections.abc import Callable

from rest_framework.test import APIClient

from accounts.models import User
from deadlines.models import Reminder, ReminderStatus

from .api_helpers import MATTERS_URL, create_deadline, create_matter

DEADLINES_URL = "/api/deadlines/"


def at_utc(year: int, month: int, day: int, hour: int) -> datetime.datetime:
    """A UTC time, to compare with a stored `send_at`."""
    return datetime.datetime(year, month, day, hour, tzinfo=datetime.UTC)


def test_creating_a_deadline_rolls_the_date_and_stores_the_skipped_days(
    priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """A New Year deadline in England and Wales moves to Monday 4 Jan, and says why."""
    priya_client = client_for(priya)
    matter = create_matter(priya_client)

    deadline = create_deadline(priya_client, matter["id"])

    assert deadline["matter"] == matter["id"]
    assert deadline["effective_date"] == "2027-01-04"
    assert deadline["status"] == "open"
    assert deadline["skipped"] == [
        {"date": "2027-01-01", "reason": "bank_holiday", "holiday": "New Year’s Day"},
        {"date": "2027-01-02", "reason": "weekend"},
        {"date": "2027-01-03", "reason": "weekend"},
    ]


def test_christmas_scenario_gives_each_member_reminders_on_23_dec_31_dec_and_4_jan(
    priya: User, tom: User, client_for: Callable[[User], APIClient]
) -> None:
    """Offsets 5, 1 and 0 count working days back past Christmas, at 09:00 London time."""
    priya_client = client_for(priya)
    matter = create_matter(priya_client, members=[str(tom.id)])

    deadline = create_deadline(priya_client, matter["id"])

    expected = {
        (5, at_utc(2026, 12, 23, 9)),
        (1, at_utc(2026, 12, 31, 9)),
        (0, at_utc(2027, 1, 4, 9)),
    }
    for member in (priya, tom):
        reminders = Reminder.objects.filter(deadline_id=deadline["id"], recipient=member)
        assert set(reminders.values_list("offset_days", "send_at")) == expected
        assert set(reminders.values_list("status", flat=True)) == {"scheduled"}


def test_a_summer_reminder_is_stored_as_08_00_utc(
    priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """09:00 London time is 08:00 UTC in British Summer Time."""
    priya_client = client_for(priya)
    matter = create_matter(priya_client)

    deadline = create_deadline(priya_client, matter["id"], nominal_date="2027-07-07")

    reminder = Reminder.objects.get(deadline_id=deadline["id"], offset_days=0)
    assert reminder.send_at == at_utc(2027, 7, 7, 8)


def test_a_non_member_gets_404_for_deadlines(
    priya: User, outsider: User, client_for: Callable[[User], APIClient]
) -> None:
    """Deadlines are invisible to a user who is not a member of their matter."""
    priya_client = client_for(priya)
    matter = create_matter(priya_client)
    deadline = create_deadline(priya_client, matter["id"])
    outsider_client = client_for(outsider)
    matter_deadlines_url = f"{MATTERS_URL}{matter['id']}/deadlines/"

    assert outsider_client.get(matter_deadlines_url).status_code == 404
    assert outsider_client.post(matter_deadlines_url, {}, format="json").status_code == 404
    assert outsider_client.get(f"{DEADLINES_URL}{deadline['id']}/").status_code == 404
    assert outsider_client.patch(f"{DEADLINES_URL}{deadline['id']}/", {}).status_code == 404


def test_cancelling_a_deadline_cancels_unsent_reminders_and_leaves_sent_ones(
    priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """A reminder that already went out keeps its status when its deadline is cancelled."""
    priya_client = client_for(priya)
    matter = create_matter(priya_client)
    deadline = create_deadline(priya_client, matter["id"])
    Reminder.objects.filter(deadline_id=deadline["id"], offset_days=5).update(
        status=ReminderStatus.DISPATCHED
    )

    response = priya_client.patch(f"{DEADLINES_URL}{deadline['id']}/", {"status": "cancelled"})

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    statuses = dict(
        Reminder.objects.filter(deadline_id=deadline["id"]).values_list("offset_days", "status")
    )
    assert statuses == {5: "dispatched", 1: "cancelled", 0: "cancelled"}


def test_a_change_to_the_nominal_date_returns_422(
    priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """A deadline cannot move. The client must cancel it and create a new one."""
    priya_client = client_for(priya)
    deadline = create_deadline(priya_client, create_matter(priya_client)["id"])

    response = priya_client.patch(
        f"{DEADLINES_URL}{deadline['id']}/", {"nominal_date": "2027-02-01"}
    )

    assert response.status_code == 422
    assert response.json()["type"].endswith("/deadline-date-fixed")


def test_a_member_can_change_the_title_of_a_deadline(
    priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """The title is the one field that a PATCH can change on an open deadline."""
    priya_client = client_for(priya)
    deadline = create_deadline(priya_client, create_matter(priya_client)["id"])

    response = priya_client.patch(
        f"{DEADLINES_URL}{deadline['id']}/", {"title": "File and serve defence"}
    )

    assert response.status_code == 200
    assert response.json()["title"] == "File and serve defence"


def test_a_cancelled_deadline_cannot_change_again(
    priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """Cancelling is final, so a later PATCH returns 422."""
    priya_client = client_for(priya)
    deadline = create_deadline(priya_client, create_matter(priya_client)["id"])
    deadline_url = f"{DEADLINES_URL}{deadline['id']}/"
    priya_client.patch(deadline_url, {"status": "cancelled"})

    response = priya_client.patch(deadline_url, {"title": "Too late"})

    assert response.status_code == 422
    assert response.json()["type"].endswith("/deadline-cancelled")


def test_a_deadline_before_today_returns_422(
    priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """The clock in the tests is 10 Dec 2026, so 9 Dec 2026 is in the past."""
    priya_client = client_for(priya)
    matter = create_matter(priya_client)

    response = priya_client.post(
        f"{MATTERS_URL}{matter['id']}/deadlines/",
        {"title": "File defence", "nominal_date": "2026-12-09"},
        format="json",
    )

    assert response.status_code == 422
    assert response.json()["type"].endswith("/deadline-in-past")


def test_a_deadline_on_a_closed_matter_returns_422(
    priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """A closed matter takes no new deadlines."""
    priya_client = client_for(priya)
    matter = create_matter(priya_client)
    priya_client.patch(f"{MATTERS_URL}{matter['id']}/", {"status": "closed"})

    response = priya_client.post(
        f"{MATTERS_URL}{matter['id']}/deadlines/",
        {"title": "File defence", "nominal_date": "2027-01-01"},
        format="json",
    )

    assert response.status_code == 422
    assert response.json()["type"].endswith("/matter-closed")


def test_a_deadline_beyond_the_calendar_returns_422_and_creates_nothing(
    priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """A date that the bank-holiday data does not cover is refused, not guessed."""
    priya_client = client_for(priya)
    matter = create_matter(priya_client)

    response = priya_client.post(
        f"{MATTERS_URL}{matter['id']}/deadlines/",
        {"title": "File defence", "nominal_date": "2040-01-02"},
        format="json",
    )

    assert response.status_code == 422
    assert response.json()["type"].endswith("/calendar-not-covered")
    assert not Reminder.objects.exists()


def test_deleting_a_deadline_returns_405(
    priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """A deadline is cancelled, never deleted."""
    priya_client = client_for(priya)
    deadline = create_deadline(priya_client, create_matter(priya_client)["id"])

    assert priya_client.delete(f"{DEADLINES_URL}{deadline['id']}/").status_code == 405


def test_deadline_list_filters_by_status_and_effective_date(
    priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """The status and effective date filters narrow the list of a matter's deadlines."""
    priya_client = client_for(priya)
    matter = create_matter(priya_client)
    create_deadline(priya_client, matter["id"], title="New Year", nominal_date="2027-01-01")
    create_deadline(priya_client, matter["id"], title="February", nominal_date="2027-02-01")
    cancelled = create_deadline(
        priya_client, matter["id"], title="March", nominal_date="2027-03-01"
    )
    priya_client.patch(f"{DEADLINES_URL}{cancelled['id']}/", {"status": "cancelled"})

    response = priya_client.get(
        f"{MATTERS_URL}{matter['id']}/deadlines/",
        {"status": "open", "effective_date_from": "2027-01-05"},
    )

    assert [deadline["title"] for deadline in response.json()["results"]] == ["February"]
