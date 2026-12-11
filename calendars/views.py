from drf_spectacular.utils import extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import BankHoliday
from .serializers import NextWorkingDayQuerySerializer, NextWorkingDaySerializer
from .working_days import WorkingDayCalendar


class NextWorkingDayView(APIView):
    """Shows how a date rolls to the next working day in a jurisdiction."""

    @extend_schema(parameters=[NextWorkingDayQuerySerializer], responses=NextWorkingDaySerializer)
    def get(self, request: Request) -> Response:
        """Return the first working day on or after the date, and the days skipped on the way.

        A date that is already a working day returns itself, with no skipped days.
        """
        query = NextWorkingDayQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        day = query.validated_data["date"]
        jurisdiction = query.validated_data["jurisdiction"]

        holidays = BankHoliday.objects.for_division(jurisdiction).values_list("date", "title")
        calendar = WorkingDayCalendar(division=jurisdiction, holidays=dict(holidays))
        rolled = calendar.next_working_day(day)

        result = {
            "date": day,
            "jurisdiction": jurisdiction,
            "next_working_day": rolled.date,
            "skipped": rolled.skipped,
        }
        return Response(NextWorkingDaySerializer(result).data)
