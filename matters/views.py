from drf_spectacular.utils import OpenApiExample, extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.request import Request
from rest_framework.response import Response

from accounts.request_user import RequestUser

from .managers import MatterQuerySet
from .models import Matter
from .serializers import (
    MatterCreateSerializer,
    MatterListQuerySerializer,
    MatterSerializer,
    MatterUpdateSerializer,
)
from .services import MatterService

CREATE_EXAMPLE = OpenApiExample(
    "Christmas scenario matter",
    request_only=True,
    value={
        "reference": "HF-2026-0142",
        "title": "Acme Ltd v Northwind plc",
        "jurisdiction": "england-and-wales",
        "members": [],
    },
)

UPDATE_EXAMPLE = OpenApiExample(
    "Close the matter",
    request_only=True,
    value={"status": "closed"},
)


@extend_schema_view(get=extend_schema(parameters=[MatterListQuerySerializer]))
class MatterListView(generics.ListAPIView):
    """Lists the matters that the user is a member of, newest first, and creates new ones."""

    serializer_class = MatterSerializer

    def get_queryset(self) -> MatterQuerySet:
        """Return the user's matters, filtered by the query parameters."""
        filters = MatterListQuerySerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        return (
            Matter.objects.visible_to(RequestUser.of(self.request))
            .with_members()
            .matching(**filters.validated_data)
        )

    @extend_schema(
        request=MatterCreateSerializer,
        responses={201: MatterSerializer},
        examples=[CREATE_EXAMPLE],
    )
    def post(self, request: Request) -> Response:
        """Create a matter. The user becomes its owner, and listed users become members."""
        body = MatterCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        matter = MatterService.create_matter(
            owner=RequestUser.of(request),
            reference=body.validated_data["reference"],
            title=body.validated_data["title"],
            jurisdiction=body.validated_data["jurisdiction"],
            member_ids=body.validated_data["members"],
        )
        return Response(MatterSerializer(matter).data, status=status.HTTP_201_CREATED)


class MatterDetailView(generics.RetrieveAPIView):
    """Reads and changes one matter. Non-members get 404."""

    serializer_class = MatterSerializer
    http_method_names = ["get", "patch", "options"]

    def get_queryset(self) -> MatterQuerySet:
        """Return the user's matters, so another matter is not found."""
        return Matter.objects.visible_to(RequestUser.of(self.request)).with_members()

    @extend_schema(
        request=MatterUpdateSerializer, responses=MatterSerializer, examples=[UPDATE_EXAMPLE]
    )
    def patch(self, request: Request, pk: str) -> Response:
        """Change the title, status, reference or jurisdiction of a matter."""
        matter = self.get_object()
        body = MatterUpdateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        matter = MatterService.update_matter(matter=matter, **body.validated_data)
        return Response(MatterSerializer(matter).data)
