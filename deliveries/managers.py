import datetime
from typing import TYPE_CHECKING, Self

from django.db import models

if TYPE_CHECKING:
    from .models import Delivery  # noqa: F401

UNFINISHED_STATUSES = ("pending", "sending", "retrying")


class DeliveryQuerySet(models.QuerySet["Delivery"]):
    """Reads of the delivery table."""

    def stuck(self, *, last_change_before: datetime.datetime) -> Self:
        """Return the unfinished deliveries that have not changed since the cut-off."""
        return self.filter(status__in=UNFINISHED_STATUSES, updated_at__lt=last_change_before)
