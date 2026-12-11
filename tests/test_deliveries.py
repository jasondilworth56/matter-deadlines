import datetime
import json
import threading
from collections.abc import Iterator
from typing import Any

import pytest
import requests
import responses
from django.db import connection, transaction
from pytest_django import Settings
from requests import PreparedRequest

from accounts.models import User
from deadlines.models import Deadline, Reminder, ReminderStatus
from deadlines.services import DeadlineService
from deliveries.models import Delivery, DeliveryStatus
from deliveries.services import DeliveryService, RetryLater
from deliveries.tasks import send_delivery
from matter_deadlines.celery import app as celery_app
from matters.services import MatterService

MESSAGES_URL = "http://localhost:8080/v1/messages"
FIVE_DAY_REMINDERS_DUE = datetime.datetime(2026, 12, 23, 9, 0, tzinfo=datetime.UTC)


def accept(request: PreparedRequest) -> tuple[int, dict[str, str], str]:
    """Accept a message, with a message ID that is unique to its idempotency key."""
    message_id = f"msg_{request.headers['Idempotency-Key']}"
    return 202, {}, json.dumps({"id": message_id, "status": "accepted"})


@pytest.fixture(autouse=True)
def provider_base_url(settings: Settings) -> None:
    """Point the client at the URL that the fake provider answers, whatever the env says."""
    settings.PROVIDER_BASE_URL = "http://localhost:8080"


@pytest.fixture(autouse=True)
def eager_celery() -> Iterator[None]:
    """Run each queued task at once, in the test's own thread."""
    celery_app.conf.task_always_eager = True
    yield
    celery_app.conf.task_always_eager = False


@pytest.fixture
def provider() -> Iterator[responses.RequestsMock]:
    """Fake the provider's HTTP API. Each test registers the replies it needs."""
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


@pytest.fixture
def christmas_deadline(priya: User, tom: User) -> Deadline:
    """The scenario: Priya and Tom on a matter, with the New Year deadline on it."""
    matter = MatterService.create_matter(
        owner=priya,
        reference="HF-2026-0142",
        title="Acme Ltd v Northwind plc",
        jurisdiction="england-and-wales",
        member_ids=[tom.id],
    )
    return DeadlineService.create_deadline(
        matter=matter, title="File defence", nominal_date=datetime.date(2027, 1, 1)
    )


def priya_delivery(deadline: Deadline) -> Delivery:
    """Make Priya's 5-day reminder into a pending delivery, as the dispatcher does."""
    reminder = Reminder.objects.get(deadline=deadline, offset_days=5, recipient__username="priya")
    return DeliveryService.dispatch_reminder(reminder=reminder)


@pytest.mark.usefixtures("christmas_deadline")
def test_dispatch_creates_one_delivery_per_due_reminder_and_queues_its_send(
    provider: responses.RequestsMock,
    django_capture_on_commit_callbacks: Any,
) -> None:
    """On 23 Dec the two 5-day reminders go out, with the message snapshot, after commit."""
    provider.add_callback(responses.POST, MESSAGES_URL, callback=accept)

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        count = DeliveryService.dispatch_due_reminders(now=FIVE_DAY_REMINDERS_DUE)

    assert count == 2
    assert len(callbacks) == 2
    deliveries = Delivery.objects.select_related("reminder").order_by("to_address")
    assert [delivery.to_address for delivery in deliveries] == [
        "priya@harrowfinch.example",
        "tom@harrowfinch.example",
    ]
    for delivery in deliveries:
        assert delivery.idempotency_key == delivery.reminder.id
        assert delivery.subject == "Reminder: File defence due Mon 4 Jan 2027 (HF-2026-0142)"
        assert delivery.reminder.status == ReminderStatus.DISPATCHED
    assert Reminder.objects.filter(status=ReminderStatus.SCHEDULED).count() == 4


def test_dispatch_skips_cancelled_and_future_reminders(christmas_deadline: Deadline) -> None:
    """Only scheduled reminders whose time has come become deliveries."""
    DeadlineService.cancel_deadline(deadline=christmas_deadline)

    assert DeliveryService.dispatch_due_reminders(now=FIVE_DAY_REMINDERS_DUE) == 0
    assert not Delivery.objects.exists()


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
@pytest.mark.usefixtures("christmas_deadline")
def test_two_overlapping_dispatches_give_one_delivery_per_reminder(
    provider: responses.RequestsMock,
) -> None:
    """Two dispatchers that run at the same time never send a reminder twice."""
    provider.add_callback(responses.POST, MESSAGES_URL, callback=accept)
    start = threading.Barrier(2)
    counts: list[int] = []

    def dispatch() -> None:
        start.wait()
        try:
            counts.append(DeliveryService.dispatch_due_reminders(now=FIVE_DAY_REMINDERS_DUE))
        finally:
            connection.close()

    threads = [threading.Thread(target=dispatch) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(counts) in ([0, 2], [1, 1])
    assert Delivery.objects.count() == 2


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
@pytest.mark.usefixtures("christmas_deadline")
def test_dispatch_skips_reminders_that_another_dispatcher_holds() -> None:
    """A locked reminder is skipped, not waited for, so one slow run blocks no other run."""
    locked = threading.Event()
    release = threading.Event()

    def hold_the_due_reminders() -> None:
        try:
            with transaction.atomic():
                list(Reminder.objects.due(FIVE_DAY_REMINDERS_DUE).select_for_update())
                locked.set()
                release.wait(timeout=10)
        finally:
            connection.close()

    holder = threading.Thread(target=hold_the_due_reminders)
    holder.start()
    locked.wait(timeout=10)
    try:
        count = DeliveryService.dispatch_due_reminders(now=FIVE_DAY_REMINDERS_DUE)
    finally:
        release.set()
        holder.join()

    assert count == 0
    assert not Delivery.objects.exists()


def test_two_runs_of_the_send_task_make_one_provider_call(
    christmas_deadline: Deadline, provider: responses.RequestsMock
) -> None:
    """A redelivered task finds the delivery final, and does nothing."""
    provider.add_callback(responses.POST, MESSAGES_URL, callback=accept)
    delivery = priya_delivery(christmas_deadline)

    send_delivery.apply(args=(str(delivery.id),))
    send_delivery.apply(args=(str(delivery.id),))

    delivery.refresh_from_db()
    assert len(provider.calls) == 1
    assert delivery.status == DeliveryStatus.ACCEPTED
    assert delivery.provider_message_id == f"msg_{delivery.idempotency_key}"
    assert delivery.attempts == 1


def test_a_timeout_and_its_retry_use_the_same_idempotency_key(
    christmas_deadline: Deadline, provider: responses.RequestsMock
) -> None:
    """The retry carries the first attempt's key, so the provider sends the message once."""
    provider.post(MESSAGES_URL, body=requests.ReadTimeout())
    provider.add_callback(responses.POST, MESSAGES_URL, callback=accept)
    delivery = priya_delivery(christmas_deadline)

    send_delivery.apply(args=(str(delivery.id),))

    delivery.refresh_from_db()
    keys = [call.request.headers["Idempotency-Key"] for call in provider.calls]
    assert keys == [str(delivery.idempotency_key)] * 2
    assert delivery.status == DeliveryStatus.ACCEPTED
    assert delivery.attempts == 2


def test_a_4xx_goes_straight_to_failed(
    christmas_deadline: Deadline, provider: responses.RequestsMock
) -> None:
    """A retry cannot fix a request that the provider refuses, so there is no retry."""
    provider.post(MESSAGES_URL, json={"detail": "Bad address."}, status=400)
    delivery = priya_delivery(christmas_deadline)

    send_delivery.apply(args=(str(delivery.id),))

    delivery.refresh_from_db()
    assert len(provider.calls) == 1
    assert delivery.status == DeliveryStatus.FAILED
    assert "400" in delivery.last_error


def test_a_429_waits_for_the_retry_after_time(
    christmas_deadline: Deadline, provider: responses.RequestsMock
) -> None:
    """The provider says when to come back, and the retry waits that long."""
    provider.post(MESSAGES_URL, status=429, headers={"Retry-After": "30"})
    delivery = priya_delivery(christmas_deadline)

    with pytest.raises(RetryLater) as retry:
        DeliveryService.send_delivery(delivery_id=delivery.id)

    delivery.refresh_from_db()
    assert retry.value.countdown == 30
    assert delivery.status == DeliveryStatus.RETRYING


def test_a_send_that_keeps_failing_ends_as_failed_after_the_last_attempt(
    christmas_deadline: Deadline, provider: responses.RequestsMock
) -> None:
    """The retries stop at the attempt limit, and the delivery records the last error."""
    provider.post(MESSAGES_URL, status=503)
    delivery = priya_delivery(christmas_deadline)

    send_delivery.apply(args=(str(delivery.id),))

    delivery.refresh_from_db()
    assert len(provider.calls) == DeliveryService.MAX_ATTEMPTS
    assert delivery.status == DeliveryStatus.FAILED
    assert "503" in delivery.last_error


def test_the_sweeper_queues_a_stuck_sending_delivery_again(
    christmas_deadline: Deadline,
    provider: responses.RequestsMock,
    django_capture_on_commit_callbacks: Any,
) -> None:
    """A delivery left in `sending` by a dead worker is sent again with the same key."""
    provider.add_callback(responses.POST, MESSAGES_URL, callback=accept)
    delivery = priya_delivery(christmas_deadline)
    an_hour_ago = FIVE_DAY_REMINDERS_DUE - datetime.timedelta(hours=1)
    Delivery.objects.filter(id=delivery.id).update(
        status=DeliveryStatus.SENDING, updated_at=an_hour_ago
    )

    with django_capture_on_commit_callbacks(execute=True):
        count = DeliveryService.requeue_stuck_deliveries(now=FIVE_DAY_REMINDERS_DUE)

    delivery.refresh_from_db()
    assert count == 1
    assert delivery.status == DeliveryStatus.ACCEPTED
    assert provider.calls[0].request.headers["Idempotency-Key"] == str(delivery.idempotency_key)


def test_the_sweeper_leaves_a_recent_sending_delivery_alone(
    christmas_deadline: Deadline,
) -> None:
    """A send that started a moment ago is still in progress, not stuck."""
    delivery = priya_delivery(christmas_deadline)
    Delivery.objects.filter(id=delivery.id).update(
        status=DeliveryStatus.SENDING, updated_at=FIVE_DAY_REMINDERS_DUE
    )

    assert DeliveryService.requeue_stuck_deliveries(now=FIVE_DAY_REMINDERS_DUE) == 0
