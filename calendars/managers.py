from typing import TYPE_CHECKING, Self

from django.db import models

if TYPE_CHECKING:
    from .models import BankHoliday  # noqa: F401


class BankHolidayQuerySet(models.QuerySet["BankHoliday"]):
    """Reads of the bank-holiday table."""

    def for_division(self, division: str) -> Self:
        """Return the holidays of one division."""
        return self.filter(division=division)
