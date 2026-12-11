import datetime

import pytest

from calendars.errors import CalendarNotCoveredError
from calendars.working_days import SkippedDay, WorkingDayCalendar

NEW_YEAR = datetime.date(2027, 1, 1)
SECOND_JANUARY = datetime.date(2027, 1, 4)


def calendar_for(division: str) -> WorkingDayCalendar:
    """A calendar that covers 2027, with the New Year holidays that GOV.UK lists."""
    holidays = {NEW_YEAR: "New Year’s Day"}
    if division == "scotland":
        holidays[SECOND_JANUARY] = "2nd January"
    return WorkingDayCalendar(division=division, holidays=holidays)


@pytest.mark.parametrize(
    ("division", "day", "expected_date", "expected_skipped"),
    [
        pytest.param(
            "england-and-wales",
            NEW_YEAR,
            datetime.date(2027, 1, 4),
            (
                SkippedDay(NEW_YEAR, "bank_holiday", "New Year’s Day"),
                SkippedDay(datetime.date(2027, 1, 2), "weekend"),
                SkippedDay(datetime.date(2027, 1, 3), "weekend"),
            ),
            id="new year rolls to Monday 4 Jan in England and Wales",
        ),
        pytest.param(
            "scotland",
            NEW_YEAR,
            datetime.date(2027, 1, 5),
            (
                SkippedDay(NEW_YEAR, "bank_holiday", "New Year’s Day"),
                SkippedDay(datetime.date(2027, 1, 2), "weekend"),
                SkippedDay(datetime.date(2027, 1, 3), "weekend"),
                SkippedDay(SECOND_JANUARY, "bank_holiday", "2nd January"),
            ),
            id="new year rolls to Tuesday 5 Jan in Scotland",
        ),
        pytest.param(
            "england-and-wales",
            datetime.date(2027, 1, 8),
            datetime.date(2027, 1, 8),
            (),
            id="a working Friday does not move",
        ),
        pytest.param(
            "england-and-wales",
            datetime.date(2027, 1, 9),
            datetime.date(2027, 1, 11),
            (
                SkippedDay(datetime.date(2027, 1, 9), "weekend"),
                SkippedDay(datetime.date(2027, 1, 10), "weekend"),
            ),
            id="a weekend rolls to Monday",
        ),
    ],
)
def test_next_working_day_rolls_past_weekends_and_bank_holidays(
    division: str,
    day: datetime.date,
    expected_date: datetime.date,
    expected_skipped: tuple[SkippedDay, ...],
) -> None:
    """A date rolls forward past non-working days, and the result lists each day it skipped."""
    rolled = calendar_for(division).next_working_day(day)

    assert rolled.date == expected_date
    assert rolled.skipped == expected_skipped


def test_a_date_beyond_coverage_is_rejected() -> None:
    """The calendar refuses to guess for a year that has no bank-holiday data."""
    with pytest.raises(CalendarNotCoveredError, match="No bank-holiday data for scotland in 2028."):
        calendar_for("scotland").next_working_day(datetime.date(2028, 3, 1))


def test_a_roll_into_an_uncovered_year_is_rejected() -> None:
    """A roll that runs past the last covered year is refused, not finished with a guess."""
    calendar = WorkingDayCalendar(
        division="england-and-wales",
        holidays={datetime.date(2027, 12, 31): "Made-up holiday"},
    )

    with pytest.raises(CalendarNotCoveredError, match="in 2028"):
        calendar.next_working_day(datetime.date(2027, 12, 31))
