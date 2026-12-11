from matter_deadlines.errors import DomainError


class DeadlineInPastError(DomainError):
    """A new deadline falls before today."""

    problem_type = "deadline-in-past"
    title = "Deadline in the past"
    status = 422


class MatterClosedError(DomainError):
    """A closed matter takes no new deadlines."""

    problem_type = "matter-closed"
    title = "Matter closed"
    status = 422


class DeadlineDateFixedError(DomainError):
    """A deadline's nominal date cannot change after creation."""

    problem_type = "deadline-date-fixed"
    title = "Deadline date cannot change"
    status = 422


class DeadlineCancelledError(DomainError):
    """A cancelled deadline cannot change again."""

    problem_type = "deadline-cancelled"
    title = "Deadline cancelled"
    status = 422
