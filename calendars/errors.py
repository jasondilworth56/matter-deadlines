from matter_deadlines.errors import DomainError


class CalendarNotCoveredError(DomainError):
    """The bank-holiday data does not cover the year of a date."""

    problem_type = "calendar-not-covered"
    title = "Date outside the bank-holiday calendar"
    status = 422
