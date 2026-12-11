import uuid
from typing import TYPE_CHECKING, ClassVar

from django.conf import settings
from django.db import models

from matters.models import Matter

from .managers import DeadlineQuerySet, ReminderQuerySet

if TYPE_CHECKING:
    from django.db.models.manager import RelatedManager


class DeadlineStatus(models.TextChoices):
    """Whether a deadline still stands."""

    OPEN = "open", "Open"
    CANCELLED = "cancelled", "Cancelled"


class ReminderStatus(models.TextChoices):
    """Where a reminder is on its way to the provider."""

    SCHEDULED = "scheduled", "Scheduled"
    CANCELLED = "cancelled", "Cancelled"
    DISPATCHED = "dispatched", "Dispatched"


class Deadline(models.Model):
    """A dated deadline on a matter, rolled to a working day."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    matter = models.ForeignKey(Matter, on_delete=models.CASCADE, related_name="deadlines")
    title = models.CharField(max_length=200)
    nominal_date = models.DateField()
    effective_date = models.DateField()
    skipped = models.JSONField(default=list)
    status = models.CharField(
        max_length=10, choices=DeadlineStatus.choices, default=DeadlineStatus.OPEN
    )
    created_at = models.DateTimeField(auto_now_add=True)

    if TYPE_CHECKING:
        objects: ClassVar[DeadlineQuerySet]
        reminders: RelatedManager["Reminder"]
        matter_id: uuid.UUID
    else:
        objects = DeadlineQuerySet.as_manager()

    class Meta:
        indexes = [
            models.Index(
                fields=["effective_date"],
                condition=models.Q(status=DeadlineStatus.OPEN),
                name="deadline_open_effective_date",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} on {self.effective_date}"


class Reminder(models.Model):
    """One message to one member, a number of working days before a deadline."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    deadline = models.ForeignKey(Deadline, on_delete=models.CASCADE, related_name="reminders")
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reminders"
    )
    offset_days = models.PositiveSmallIntegerField()
    send_at = models.DateTimeField()
    status = models.CharField(
        max_length=10, choices=ReminderStatus.choices, default=ReminderStatus.SCHEDULED
    )

    if TYPE_CHECKING:
        objects: ClassVar[ReminderQuerySet]
        deadline_id: uuid.UUID
        recipient_id: uuid.UUID
    else:
        objects = ReminderQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["deadline", "recipient", "offset_days"],
                condition=models.Q(status=ReminderStatus.SCHEDULED),
                name="reminder_one_live_per_offset",
            ),
        ]
        indexes = [
            models.Index(
                fields=["send_at"],
                condition=models.Q(status=ReminderStatus.SCHEDULED),
                name="reminder_scheduled_send_at",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.recipient_id}, {self.offset_days} days before {self.deadline_id}"
