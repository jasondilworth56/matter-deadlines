from typing import TYPE_CHECKING, Self

from django.db import models

if TYPE_CHECKING:
    from accounts.models import User

    from .models import Matter  # noqa: F401


class MatterQuerySet(models.QuerySet["Matter"]):
    """Reads of the matter table."""

    def visible_to(self, user: "User") -> Self:
        """Return only the matters that `user` is a member of."""
        return self.filter(memberships__user=user)

    def with_members(self) -> Self:
        """Load each matter's memberships in one extra query."""
        return self.prefetch_related("memberships")

    def matching(self, *, status: str | None = None, jurisdiction: str | None = None) -> Self:
        """Apply the list filters that the request gives. A missing filter matches all."""
        queryset = self
        if status is not None:
            queryset = queryset.filter(status=status)
        if jurisdiction is not None:
            queryset = queryset.filter(jurisdiction=jurisdiction)
        return queryset
