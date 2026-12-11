from matter_deadlines.errors import DomainError


class ReferenceInUseError(DomainError):
    """Another matter already has this reference."""

    problem_type = "reference-in-use"
    title = "Reference already in use"
    status = 422


class MatterFieldLockedError(DomainError):
    """A matter's reference or jurisdiction cannot change once it has deadlines."""

    problem_type = "matter-field-locked"
    title = "Matter field locked"
    status = 422


class UnknownUsersError(DomainError):
    """A member list names a user who does not exist."""

    problem_type = "unknown-users"
    title = "Unknown users"
    status = 422
