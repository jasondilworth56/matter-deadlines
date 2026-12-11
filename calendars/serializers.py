from rest_framework import serializers

from .models import Division


class BankHolidayEventSerializer(serializers.Serializer):
    """One holiday in a GOV.UK division."""

    title = serializers.CharField(max_length=200)
    date = serializers.DateField()


class DivisionCalendarSerializer(serializers.Serializer):
    """The list of holidays for one GOV.UK division."""

    events = BankHolidayEventSerializer(many=True)


class GovUkBankHolidaysSerializer(serializers.Serializer):
    """The whole GOV.UK payload. Every division must be present."""

    def get_fields(self) -> dict[str, serializers.Field]:
        """Declare one field per division, because the GOV.UK keys contain hyphens."""
        return {division.value: DivisionCalendarSerializer() for division in Division}
