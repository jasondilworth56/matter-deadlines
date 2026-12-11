from rest_framework.exceptions import NotAuthenticated
from rest_framework.request import Request

from .models import User


class RequestUser:
    """Typed access to the user behind an API request."""

    @classmethod
    def of(cls, request: Request) -> User:
        """Return the signed-in user, or refuse an anonymous request with a 401."""
        user = request.user
        if not isinstance(user, User):
            raise NotAuthenticated
        return user
