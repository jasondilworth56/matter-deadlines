from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiExample, extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.request import Request
from rest_framework.response import Response

from accounts.request_user import RequestUser
from matter_deadlines.pagination import SendAtCursorPagination
from matters.models import Matter

from .managers import DeadlineQuerySet, ReminderQuerySet
from .models import Deadline, Reminder
from .serializers import (
    DeadlineCreateSerializer,
    DeadlineListQuerySerializer,
    DeadlineSerializer,
    DeadlineUpdateSerializer,
    ReminderSerializer,
)
from .services import DeadlineService

CREATE_EXAMPLE = OpenApiExample(
    "Christmas scenario deadline",
    request_only=True,
    value={"title": "File defence", "nominal_date": "2027-01-01"},
)

CANCEL_EXAMPLE = OpenApiExample(
    "Cancel the deadline",
    request_only=True,
    value={"status": "cancelled"},
)


@extend_schema_view(get=extend_schema(parameters=[DeadlineListQuerySerializer]))
class MatterDeadlineListView(generics.ListAPIView):
    """Lists a matter's deadlines, newest first, and creates new ones."""

    serializer_class = DeadlineSerializer

    def get_matter(self) -> Matter:
        """Return the matter in the URL, or 404 if the user is not a member."""
        matters = Matter.objects.visible_to(RequestUser.of(self.request))
        return get_object_or_404(matters, pk=self.kwargs["matter_id"])

    def get_queryset(self) -> DeadlineQuerySet:
        """Return the matter's deadlines, filtered by the query parameters."""
        filters = DeadlineListQuerySerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        return Deadline.objects.filter(matter=self.get_matter()).matching(**filters.validated_data)

    @extend_schema(
        request=DeadlineCreateSerializer,
        responses={201: DeadlineSerializer},
        examples=[CREATE_EXAMPLE],
    )
    def post(self, request: Request, matter_id: str) -> Response:
        """Create a deadline. Each member gets a reminder for each configured offset."""
        matter = self.get_matter()
        body = DeadlineCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        deadline = DeadlineService.create_deadline(matter=matter, **body.validated_data)
        return Response(DeadlineSerializer(deadline).data, status=status.HTTP_201_CREATED)


class DeadlineDetailView(generics.RetrieveAPIView):
    """Reads one deadline, changes its title or cancels it. Non-members get 404."""

    serializer_class = DeadlineSerializer
    http_method_names = ["get", "patch", "options"]

    def get_queryset(self) -> DeadlineQuerySet:
        """Return the deadlines on the user's matters, so another deadline is not found."""
        return Deadline.objects.visible_to(RequestUser.of(self.request))

    @extend_schema(
        request=DeadlineUpdateSerializer, responses=DeadlineSerializer, examples=[CANCEL_EXAMPLE]
    )
    def patch(self, request: Request, pk: str) -> Response:
        """Change the title, or cancel the deadline with its unsent reminders."""
        deadline = self.get_object()
        body = DeadlineUpdateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        deadline = DeadlineService.update_deadline(deadline=deadline, **body.validated_data)
        return Response(DeadlineSerializer(deadline).data)


class DeadlineReminderListView(generics.ListAPIView):
    """Lists a deadline's reminders in send order, each with its delivery state."""

    serializer_class = ReminderSerializer
    pagination_class = SendAtCursorPagination

    def get_queryset(self) -> ReminderQuerySet:
        """Return the deadline's reminders, or 404 if the user is not on its matter."""
        deadlines = Deadline.objects.visible_to(RequestUser.of(self.request))
        deadline = get_object_or_404(deadlines, pk=self.kwargs["deadline_id"])
        return Reminder.objects.for_deadline(deadline).with_delivery()
