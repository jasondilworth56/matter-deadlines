import datetime
from collections.abc import Callable

from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from accounts.models import User
from deadlines.models import Deadline, Reminder
from deadlines.services import DeadlineService
from deliveries.models import DeliveryStatus
from deliveries.services import DeliveryService
from matters.services import MatterService

DEADLINES_URL = "/api/deadlines/"


def reminders_url(deadline: Deadline) -> str:
    """The reminders list of one deadline."""
    return f"{DEADLINES_URL}{deadline.id}/reminders/"


def test_the_reminders_list_shows_each_reminder_with_its_delivery_in_send_order(
    christmas_deadline: Deadline, priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """A dispatched reminder carries its delivery summary, and a scheduled one has null."""
    reminder = Reminder.objects.get(
        deadline=christmas_deadline, offset_days=5, recipient__username="priya"
    )
    delivery = DeliveryService.dispatch_reminder(reminder=reminder)

    response = client_for(priya).get(reminders_url(christmas_deadline))

    assert response.status_code == 200
    results = response.json()["results"]
    assert [item["send_at"] for item in results] == sorted(item["send_at"] for item in results)
    assert len(results) == 6
    dispatched = next(item for item in results if item["id"] == str(reminder.id))
    assert dispatched == {
        "id": str(reminder.id),
        "recipient": str(priya.id),
        "offset_days": 5,
        "send_at": "2026-12-23T09:00:00Z",
        "status": "dispatched",
        "delivery": {
            "id": str(delivery.id),
            "status": DeliveryStatus.PENDING,
            "attempts": 0,
            "updated_at": delivery.updated_at.isoformat().replace("+00:00", "Z"),
        },
    }
    assert [item["delivery"] for item in results if item["id"] != str(reminder.id)] == [None] * 5


def test_a_non_member_gets_404_for_the_reminders_list(
    christmas_deadline: Deadline, outsider: User, client_for: Callable[[User], APIClient]
) -> None:
    """The reminders of a deadline are invisible to a user who is not on its matter."""
    response = client_for(outsider).get(reminders_url(christmas_deadline))

    assert response.status_code == 404


def test_the_reminders_list_runs_a_fixed_number_of_queries_as_reminders_increase(
    priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """Each delivery loads in the same query as its reminder, so more rows add no queries."""
    priya_client = client_for(priya)
    small = deadline_with_dispatched_reminders(priya, reference="HF-1", extra_members=0)
    large = deadline_with_dispatched_reminders(priya, reference="HF-2", extra_members=4)

    with CaptureQueriesContext(connection) as small_queries:
        small_response = priya_client.get(reminders_url(small))
    with CaptureQueriesContext(connection) as large_queries:
        large_response = priya_client.get(reminders_url(large))

    assert len(small_response.json()["results"]) == 3
    assert len(large_response.json()["results"]) == 15
    assert len(small_queries) == len(large_queries) == 2


def deadline_with_dispatched_reminders(
    owner: User, *, reference: str, extra_members: int
) -> Deadline:
    """A deadline with 3 reminders per member, where each 5-day reminder has a delivery."""
    members = [
        User.objects.create_user(username=f"{reference}-member-{number}", email="m@example.test")
        for number in range(extra_members)
    ]
    matter = MatterService.create_matter(
        owner=owner,
        reference=reference,
        title="Query count",
        jurisdiction="england-and-wales",
        member_ids=[member.id for member in members],
    )
    deadline = DeadlineService.create_deadline(
        matter=matter, title="File defence", nominal_date=datetime.date(2027, 1, 1)
    )
    for reminder in Reminder.objects.filter(deadline=deadline, offset_days=5):
        DeliveryService.dispatch_reminder(reminder=reminder)
    return deadline
