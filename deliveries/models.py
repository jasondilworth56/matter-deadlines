import uuid
from typing import TYPE_CHECKING, ClassVar

from django.db import models

from deadlines.models import Reminder

from .managers import DeliveryQuerySet


class DeliveryStatus(models.TextChoices):
    """Where one send is, from the queue to the provider's last report."""

    PENDING = "pending", "Pending"
    SENDING = "sending", "Sending"
    RETRYING = "retrying", "Retrying"
    ACCEPTED = "accepted", "Accepted"
    DELIVERED = "delivered", "Delivered"
    BOUNCED = "bounced", "Bounced"
    FAILED = "failed", "Failed"


class Delivery(models.Model):
    """The one send of one reminder, with a snapshot of the message for audit."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reminder = models.OneToOneField(Reminder, on_delete=models.CASCADE, related_name="delivery")
    idempotency_key = models.UUIDField(unique=True)
    status = models.CharField(
        max_length=10, choices=DeliveryStatus.choices, default=DeliveryStatus.PENDING
    )
    attempts = models.PositiveSmallIntegerField(default=0)
    provider_message_id = models.CharField(max_length=100, unique=True, null=True, blank=True)
    to_address = models.CharField(max_length=254)
    subject = models.CharField(max_length=200)
    body = models.TextField()
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    if TYPE_CHECKING:
        objects: ClassVar[DeliveryQuerySet]
        reminder_id: uuid.UUID
    else:
        objects = DeliveryQuerySet.as_manager()

    class Meta:
        verbose_name_plural = "deliveries"
        indexes = [
            models.Index(fields=["status", "updated_at"], name="delivery_status_updated_at"),
        ]

    def __str__(self) -> str:
        return f"Delivery of {self.reminder_id}: {self.status}"


class WebhookEventType(models.TextChoices):
    """The status events that the provider reports about a message."""

    SENT = "message.sent", "Sent"
    DELIVERED = "message.delivered", "Delivered"
    BOUNCED = "message.bounced", "Bounced"
    FAILED = "message.failed", "Failed"


class WebhookEvent(models.Model):
    """One provider callback, kept once per event ID for audit and to ignore a repeat."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event_id = models.CharField(max_length=255, unique=True)
    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name="webhook_events")
    event_type = models.CharField(max_length=20, choices=WebhookEventType.choices)
    payload = models.JSONField()
    received_at = models.DateTimeField(auto_now_add=True)

    if TYPE_CHECKING:
        delivery_id: uuid.UUID

    def __str__(self) -> str:
        return f"{self.event_type} {self.event_id}"
