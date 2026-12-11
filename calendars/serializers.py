from typing import Any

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


class SkippedDaySerializer(serializers.Serializer):
    """A day that a roll skipped. `holiday` appears only for a bank holiday."""

    date = serializers.DateField()
    reason = serializers.ChoiceField(choices=["weekend", "bank_holiday"])
    holiday = serializers.CharField(required=False)

    def to_representation(self, instance: Any) -> dict[str, Any]:
        """Leave out `holiday` when the day is a weekend."""
        data = super().to_representation(instance)
        if data.get("holiday") is None:
            data.pop("holiday", None)
        return data


class NextWorkingDayQuerySerializer(serializers.Serializer):
    """The query parameters of the calendar lookup."""

    date = serializers.DateField()
    jurisdiction = serializers.ChoiceField(choices=Division.choices)


class NextWorkingDaySerializer(serializers.Serializer):
    """The result of the calendar lookup."""

    date = serializers.DateField()
    jurisdiction = serializers.CharField()
    next_working_day = serializers.DateField()
    skipped = SkippedDaySerializer(many=True)
