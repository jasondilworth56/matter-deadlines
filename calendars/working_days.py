"""The working-day rules. Pure Python with no Django import, so tests use it directly."""

import datetime
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from .errors import CalendarNotCoveredError

SATURDAY = 5

SkipReason = Literal["weekend", "bank_holiday"]


@dataclass(frozen=True)
class SkippedDay:
    """A non-working day that a roll moved past. Only a bank holiday has a title."""

    date: datetime.date
    reason: SkipReason
    holiday: str | None = None


@dataclass(frozen=True)
class RolledDate:
    """The working day that a date rolls to, and the days that the roll skipped."""

    date: datetime.date
    skipped: tuple[SkippedDay, ...]


class WorkingDayCalendar:
    """The working days of one division: no weekends and no bank holidays."""

    def __init__(self, *, division: str, holidays: Mapping[datetime.date, str]) -> None:
        self.division = division
        self.holidays = holidays
        years = {holiday.year for holiday in holidays}
        self.first_year = min(years, default=None)
        self.last_year = max(years, default=None)

    def next_working_day(self, day: datetime.date) -> RolledDate:
        """Return `day` if it is a working day, or else the next working day after it."""
        skipped: list[SkippedDay] = []
        while (skipped_day := self._skipped_day(day)) is not None:
            skipped.append(skipped_day)
            day += datetime.timedelta(days=1)
        return RolledDate(date=day, skipped=tuple(skipped))

    def working_days_before(self, day: datetime.date, count: int) -> datetime.date:
        """Return the working day `count` working days before `day`. A count of 0 gives `day`."""
        while count > 0:
            day -= datetime.timedelta(days=1)
            if self._skipped_day(day) is None:
                count -= 1
        return day

    def _skipped_day(self, day: datetime.date) -> SkippedDay | None:
        """Return why `day` is not a working day, or None if it is one."""
        self._check_covered(day)
        if day in self.holidays:
            return SkippedDay(day, "bank_holiday", self.holidays[day])
        if day.weekday() >= SATURDAY:
            return SkippedDay(day, "weekend")
        return None

    def _check_covered(self, day: datetime.date) -> None:
        """Refuse a date in a year that the bank-holiday data does not cover."""
        if self.first_year is None or self.last_year is None:
            covered = False
        else:
            covered = self.first_year <= day.year <= self.last_year
        if not covered:
            raise CalendarNotCoveredError(
                f"No bank-holiday data for {self.division} in {day.year}."
            )
