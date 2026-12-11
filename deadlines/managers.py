import datetime
from typing import TYPE_CHECKING, Self

from django.db import models

if TYPE_CHECKING:
    from accounts.models import User

    from .models import Deadline, Reminder  # noqa: F401


class DeadlineQuerySet(models.QuerySet["Deadline"]):
    """Reads of the deadline table."""

    def visible_to(self, user: "User") -> Self:
        """Return only the deadlines on matters that `user` is a member of."""
        return self.filter(matter__memberships__user=user)

    def matching(
        self,
        *,
        status: str | None = None,
        effective_date_from: datetime.date | None = None,
        effective_date_to: datetime.date | None = None,
    ) -> Self:
        """Apply the list filters that the request gives. A missing filter matches all."""
        queryset = self
        if status is not None:
            queryset = queryset.filter(status=status)
        if effective_date_from is not None:
            queryset = queryset.filter(effective_date__gte=effective_date_from)
        if effective_date_to is not None:
            queryset = queryset.filter(effective_date__lte=effective_date_to)
        return queryset


class ReminderQuerySet(models.QuerySet["Reminder"]):
    """Reads of the reminder table."""

    def due(self, now: datetime.datetime) -> Self:
        """Return the scheduled reminders whose send time has come, oldest first."""
        return self.filter(status="scheduled", send_at__lte=now).order_by("send_at")

    def for_deadline(self, deadline: "Deadline") -> Self:
        """Return the reminders of one deadline."""
        return self.filter(deadline=deadline)

    def with_delivery(self) -> Self:
        """Load each reminder's delivery, if any, in the same query."""
        return self.select_related("delivery")
