import datetime
from typing import TYPE_CHECKING, Self

from django.db import models

if TYPE_CHECKING:
    from accounts.models import User

    from .models import Deadline  # noqa: F401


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
