from django.conf import settings
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.exceptions import NotFound
from rest_framework.request import Request
from rest_framework.response import Response


class DemoTokenView(ObtainAuthToken):
    """Gives a persona's API token for the demo password. It does not exist outside demo mode."""

    def post(self, request: Request, *args: object, **kwargs: object) -> Response:
        """Return the token, or 404 when demo mode is off."""
        if not settings.DEMO_MODE:
            raise NotFound
        return super().post(request, *args, **kwargs)
