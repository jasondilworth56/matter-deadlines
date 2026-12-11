import uuid

from celery import Task, shared_task
from django.utils import timezone

from .errors import RetryLater
from .services import DeliveryService


@shared_task
def dispatch_due_reminders() -> int:
    """Make the due reminders into deliveries and queue their sends."""
    return DeliveryService.dispatch_due_reminders(now=timezone.now())


@shared_task
def requeue_stuck_deliveries() -> int:
    """Queue again the deliveries that stopped before they finished."""
    return DeliveryService.requeue_stuck_deliveries(now=timezone.now())


@shared_task(bind=True, acks_late=True, reject_on_worker_lost=True, max_retries=None)
def send_delivery(self: Task, delivery_id: str) -> None:
    """Send one delivery. The service counts the attempts, so Celery's retry limit is off."""
    try:
        DeliveryService.send_delivery(delivery_id=uuid.UUID(delivery_id))
    except RetryLater as retry:
        raise self.retry(countdown=retry.countdown) from retry
