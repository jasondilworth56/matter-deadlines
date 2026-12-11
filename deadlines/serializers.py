from rest_framework import serializers

from calendars.serializers import SkippedDaySerializer
from deliveries.serializers import DeliverySummarySerializer

from .models import DeadlineStatus


class DeadlineListQuerySerializer(serializers.Serializer):
    """The optional filters of a matter's deadline list."""

    status = serializers.ChoiceField(choices=DeadlineStatus.choices, required=False)
    effective_date_from = serializers.DateField(required=False)
    effective_date_to = serializers.DateField(required=False)


class DeadlineCreateSerializer(serializers.Serializer):
    """The body of a new deadline."""

    title = serializers.CharField(max_length=200)
    nominal_date = serializers.DateField()


class DeadlineUpdateSerializer(serializers.Serializer):
    """The fields that a PATCH can name. Only the title changes, and status only to cancelled."""

    title = serializers.CharField(max_length=200, required=False)
    status = serializers.ChoiceField(choices=DeadlineStatus.choices, required=False)
    nominal_date = serializers.DateField(required=False)


class DeadlineSerializer(serializers.Serializer):
    """A deadline with its rolled date and the days that the roll skipped."""

    id = serializers.UUIDField()
    matter = serializers.UUIDField(source="matter_id")
    title = serializers.CharField()
    nominal_date = serializers.DateField()
    effective_date = serializers.DateField()
    skipped = SkippedDaySerializer(many=True)
    status = serializers.CharField()
    created_at = serializers.DateTimeField()


class ReminderSerializer(serializers.Serializer):
    """A reminder with its delivery, or null if it has not gone out yet."""

    id = serializers.UUIDField()
    recipient = serializers.UUIDField(source="recipient_id")
    offset_days = serializers.IntegerField()
    send_at = serializers.DateTimeField()
    status = serializers.CharField()
    delivery = DeliverySummarySerializer(allow_null=True)
