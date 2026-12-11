"""Views that raise each kind of error, so tests can check the Problem Details shape."""

from django.http import Http404
from django.urls import path
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from matter_deadlines.errors import DomainError


class MatterClosedError(DomainError):
    """A rule error with its own type, title and status."""

    problem_type = "matter-closed"
    title = "Matter is closed"
    status = 409


class ClosedMatterService:
    """A service that always breaks a business rule."""

    @classmethod
    def add_deadline(cls) -> None:
        """Refuse the change, as a real service does when a rule fails."""
        raise MatterClosedError("Matter HF-2026-0142 is closed.")


class DeadlineInputSerializer(serializers.Serializer):
    """Accepts a title only."""

    title = serializers.CharField()


class MemberInputSerializer(serializers.Serializer):
    """Accepts one member reference."""

    user = serializers.UUIDField()


class MatterInputSerializer(serializers.Serializer):
    """Nests a list of members, so its errors nest too."""

    reference = serializers.CharField()
    members = MemberInputSerializer(many=True)


class OpenView(APIView):
    """A view that anyone can call."""

    permission_classes = [AllowAny]


class ValidationView(OpenView):
    """Checks the request body with a serializer."""

    def post(self, request: Request) -> Response:
        """Return 200 only for a valid body."""
        DeadlineInputSerializer(data=request.data).is_valid(raise_exception=True)
        return Response({})


class NestedValidationView(OpenView):
    """Checks a request body with nested fields."""

    def post(self, request: Request) -> Response:
        """Return 200 only for a valid body."""
        MatterInputSerializer(data=request.data).is_valid(raise_exception=True)
        return Response({})


class MissingView(OpenView):
    """Raises Django's Http404, as a queryset lookup does."""

    def get(self, request: Request) -> Response:
        """Never find the object."""
        raise Http404


class DomainErrorView(OpenView):
    """Calls a service that raises a DomainError."""

    def post(self, request: Request) -> Response:
        """Let the domain error reach the exception handler."""
        ClosedMatterService.add_deadline()
        return Response({})


class ProtectedView(APIView):
    """Uses the default permissions, so it needs a token."""

    def get(self, request: Request) -> Response:
        """Return 200 for an authenticated user."""
        return Response({})


urlpatterns = [
    path("validation/", ValidationView.as_view()),
    path("nested-validation/", NestedValidationView.as_view()),
    path("missing/", MissingView.as_view()),
    path("domain-error/", DomainErrorView.as_view()),
    path("protected/", ProtectedView.as_view()),
]
