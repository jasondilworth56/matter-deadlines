from typing import ClassVar


class DomainError(Exception):
    """A broken business rule. The API returns it as a Problem Details response."""

    problem_type: ClassVar[str]
    title: ClassVar[str]
    status: ClassVar[int]
