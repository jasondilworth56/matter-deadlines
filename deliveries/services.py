import datetime
import random
import uuid
from typing import Any

from django.db import IntegrityError, transaction

from deadlines.models import Reminder, ReminderStatus

from .errors import RetryLater, UnknownDeliveryError
from .models import Delivery, DeliveryStatus, WebhookEvent, WebhookEventType
from .provider_client import ProviderClient, SendResult
from .transitions import FINAL_STATUSES, DeliveryTransitions


class DeliveryService:
    """Turns due reminders into deliveries, sends them, and finds the stuck ones."""

    DISPATCH_BATCH_SIZE = 100
    MAX_ATTEMPTS = 5
    BACKOFF_BASE_SECONDS = 2.0
    BACKOFF_CAP_SECONDS = 60.0
    STUCK_AFTER = datetime.timedelta(minutes=10)

    @classmethod
    def dispatch_due_reminders(cls, *, now: datetime.datetime) -> int:
        """Make each due reminder into a delivery, in batches. Return how many it made."""
        total = 0
        while True:
            with transaction.atomic():
                batch = list(
                    Reminder.objects.due(now)
                    .select_related("deadline__matter", "recipient")
                    .select_for_update(skip_locked=True, of=("self",))[: cls.DISPATCH_BATCH_SIZE]
                )
                for reminder in batch:
                    cls.dispatch_reminder(reminder=reminder)
            total += len(batch)
            if len(batch) < cls.DISPATCH_BATCH_SIZE:
                return total

    @classmethod
    @transaction.atomic
    def dispatch_reminder(cls, *, reminder: Reminder) -> Delivery:
        """Create the reminder's delivery with a message snapshot, and queue its send."""
        subject, body = cls._message_for(reminder)
        delivery = Delivery.objects.create(
            reminder=reminder,
            idempotency_key=reminder.id,
            to_address=reminder.recipient.email,
            subject=subject,
            body=body,
        )
        reminder.status = ReminderStatus.DISPATCHED
        reminder.save(update_fields=["status"])
        cls._queue_send(delivery.id)
        return delivery

    @classmethod
    def send_delivery(cls, *, delivery_id: uuid.UUID) -> None:
        """Send one delivery. A run on a final delivery does nothing, so a rerun is safe."""
        with transaction.atomic():
            delivery = Delivery.objects.select_for_update().get(id=delivery_id)
            if delivery.status in FINAL_STATUSES:
                return
            DeliveryTransitions.move(delivery, DeliveryStatus.SENDING)
            delivery.attempts += 1
            delivery.save(update_fields=["status", "attempts", "updated_at"])

        result = ProviderClient.send_message(
            idempotency_key=delivery.idempotency_key,
            to=delivery.to_address,
            subject=delivery.subject,
            body=delivery.body,
            client_reference=delivery.id,
        )

        retry_countdown = cls._record_result(delivery_id, result)
        if retry_countdown is not None:
            raise RetryLater(retry_countdown)

    @classmethod
    def requeue_stuck_deliveries(cls, *, now: datetime.datetime) -> int:
        """Queue again each delivery that a lost task or a dead worker left unfinished."""
        stuck_ids = list(
            Delivery.objects.stuck(last_change_before=now - cls.STUCK_AFTER).values_list(
                "id", flat=True
            )
        )
        with transaction.atomic():
            for delivery_id in stuck_ids:
                cls._queue_send(delivery_id)
        return len(stuck_ids)

    @classmethod
    @transaction.atomic
    def _record_result(cls, delivery_id: uuid.UUID, result: SendResult) -> float | None:
        """Store the outcome of one attempt. Return the retry delay, or None if it is done."""
        delivery = Delivery.objects.select_for_update().get(id=delivery_id)
        retry_countdown = None
        if result.outcome == "accepted":
            delivery.provider_message_id = result.message_id
            DeliveryTransitions.move(delivery, DeliveryStatus.ACCEPTED)
        elif result.outcome == "retry" and delivery.attempts < cls.MAX_ATTEMPTS:
            delivery.last_error = result.error
            if DeliveryTransitions.move(delivery, DeliveryStatus.RETRYING):
                retry_countdown = cls._backoff(delivery.attempts, result.retry_after)
        else:
            delivery.last_error = result.error
            DeliveryTransitions.move(delivery, DeliveryStatus.FAILED)
        delivery.save()
        return retry_countdown

    @classmethod
    def _backoff(cls, attempts: int, retry_after: int | None) -> float:
        """Return the wait before the next attempt: Retry-After, or else exponential with jitter."""
        if retry_after is not None:
            return float(retry_after)
        exponential = cls.BACKOFF_BASE_SECONDS * 2 ** (attempts - 1)
        return min(exponential, cls.BACKOFF_CAP_SECONDS) + random.uniform(
            0, cls.BACKOFF_BASE_SECONDS
        )

    @classmethod
    def _message_for(cls, reminder: Reminder) -> tuple[str, str]:
        """Return the subject and body of a reminder's message."""
        deadline = reminder.deadline
        matter = deadline.matter
        due = deadline.effective_date
        subject = (
            f"Reminder: {deadline.title} due {due:%a} {due.day} {due:%b %Y} ({matter.reference})"
        )
        body = (
            f"{deadline.title} on {matter.title} ({matter.reference}) "
            f"is due on {due:%A} {due.day} {due:%B %Y}."
        )
        return subject, body

    @classmethod
    def _queue_send(cls, delivery_id: uuid.UUID) -> None:
        """Queue the send after the transaction commits, so the task finds the row."""
        # Imported here because tasks.py imports this module.
        from .tasks import send_delivery

        transaction.on_commit(lambda: send_delivery.delay(str(delivery_id)))


class WebhookService:
    """Records the provider's status callbacks and moves each delivery forward."""

    STATUS_FOR_EVENT: dict[str, str] = {
        WebhookEventType.SENT: DeliveryStatus.ACCEPTED,
        WebhookEventType.DELIVERED: DeliveryStatus.DELIVERED,
        WebhookEventType.BOUNCED: DeliveryStatus.BOUNCED,
        WebhookEventType.FAILED: DeliveryStatus.FAILED,
    }

    @classmethod
    @transaction.atomic
    def record_webhook_event(
        cls,
        *,
        event_id: str,
        event_type: str,
        client_reference: uuid.UUID,
        message_id: str,
        payload: dict[str, Any],
    ) -> None:
        """Store one callback and move its delivery forward. A repeated event ID changes nothing."""
        delivery = Delivery.objects.select_for_update().filter(id=client_reference).first()
        if delivery is None:
            raise UnknownDeliveryError(f"No delivery has the client reference {client_reference}.")
        try:
            with transaction.atomic():
                WebhookEvent.objects.create(
                    event_id=event_id, delivery=delivery, event_type=event_type, payload=payload
                )
        except IntegrityError:
            return
        if delivery.provider_message_id is None:
            delivery.provider_message_id = message_id
        DeliveryTransitions.move(delivery, cls.STATUS_FOR_EVENT[event_type])
        delivery.save()
