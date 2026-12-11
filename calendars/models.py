from typing import TYPE_CHECKING, ClassVar

from django.db import models

from .managers import BankHolidayQuerySet


class Division(models.TextChoices):
    """A UK bank-holiday division, named by its GOV.UK slug."""

    ENGLAND_AND_WALES = "england-and-wales", "England and Wales"
    SCOTLAND = "scotland", "Scotland"
    NORTHERN_IRELAND = "northern-ireland", "Northern Ireland"


class BankHoliday(models.Model):
    """One bank holiday in one division, as GOV.UK publishes it."""

    division = models.CharField(max_length=20, choices=Division.choices)
    date = models.DateField()
    title = models.CharField(max_length=200)

    # The type stubs cannot see QuerySet methods through as_manager(). A manager
    # passes every QuerySet method through, so the checker sees the QuerySet.
    if TYPE_CHECKING:
        objects: ClassVar[BankHolidayQuerySet]
    else:
        objects = BankHolidayQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["division", "date"], name="bank_holiday_division_date"),
        ]

    def __str__(self) -> str:
        return f"{self.title} ({self.division}, {self.date})"
