from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import WebhookEventSerializer
from .services import WebhookService
from .webhook_signature import WebhookSignature

SIGNATURE_HEADERS = [
    OpenApiParameter(
        "webhook-id",
        location=OpenApiParameter.HEADER,
        required=True,
        description="The event ID. It is the same on each retry of one event.",
    ),
    OpenApiParameter(
        "webhook-timestamp",
        location=OpenApiParameter.HEADER,
        required=True,
        description="The time of the send, in Unix seconds.",
    ),
    OpenApiParameter(
        "webhook-signature",
        location=OpenApiParameter.HEADER,
        required=True,
        description="One or more `v1,` signatures, with a space between each two.",
    ),
]


class ProviderWebhookView(APIView):
    """Receives the provider's status callbacks. The signature is the authentication."""

    authentication_classes = []
    permission_classes = [AllowAny]
    parser_classes = [JSONParser]

    @extend_schema(
        request=WebhookEventSerializer, responses={200: None}, parameters=SIGNATURE_HEADERS
    )
    def post(self, request: Request) -> Response:
        """Check the signature, then record the event once and move its delivery forward."""
        WebhookSignature.verify(
            event_id=request.headers.get("webhook-id", ""),
            timestamp=request.headers.get("webhook-timestamp", ""),
            signatures=request.headers.get("webhook-signature", ""),
            body=request.body,
            now=timezone.now(),
        )
        event = WebhookEventSerializer(data=request.data)
        event.is_valid(raise_exception=True)
        WebhookService.record_webhook_event(
            event_id=request.headers["webhook-id"],
            event_type=event.validated_data["type"],
            client_reference=event.validated_data["data"]["client_reference"],
            message_id=event.validated_data["data"]["message_id"],
            payload=request.data,
        )
        return Response()
