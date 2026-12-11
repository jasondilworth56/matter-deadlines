from rest_framework import serializers

from .models import WebhookEventType


class DeliverySummarySerializer(serializers.Serializer):
    """The state of a delivery, for every response that nests one."""

    id = serializers.UUIDField()
    status = serializers.CharField()
    attempts = serializers.IntegerField()
    updated_at = serializers.DateTimeField()


class WebhookEventDataSerializer(serializers.Serializer):
    """The message that a provider callback is about."""

    message_id = serializers.CharField(max_length=100)
    client_reference = serializers.UUIDField()


class WebhookEventSerializer(serializers.Serializer):
    """The body of a provider status callback."""

    type = serializers.ChoiceField(choices=WebhookEventType.choices)
    timestamp = serializers.DateTimeField()

    def get_fields(self) -> dict[str, serializers.Field]:
        """Add the `data` field here, because a class attribute would hide `Serializer.data`."""
        return {**super().get_fields(), "data": WebhookEventDataSerializer()}
