import datetime
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from calendars.models import BankHoliday
from calendars.working_days import SkippedDay, WorkingDayCalendar
from matters.models import Matter, MatterStatus

from .errors import (
    DeadlineCancelledError,
    DeadlineDateFixedError,
    DeadlineInPastError,
    MatterClosedError,
)
from .models import Deadline, DeadlineStatus, Reminder, ReminderStatus


class DeadlineService:
    """Creates, changes and cancels deadlines and their reminders."""

    @classmethod
    @transaction.atomic
    def create_deadline(
        cls, *, matter: Matter, title: str, nominal_date: datetime.date
    ) -> Deadline:
        """Roll the date to a working day, then create the deadline and each member's reminders."""
        if matter.status == MatterStatus.CLOSED:
            raise MatterClosedError(f"The matter {matter.reference} is closed.")
        today = timezone.localdate(timezone=ZoneInfo(settings.FIRM_TIME_ZONE))
        if nominal_date < today:
            raise DeadlineInPastError(f"The date {nominal_date} is before today, {today}.")

        calendar = cls._calendar_for(matter.jurisdiction)
        rolled = calendar.next_working_day(nominal_date)
        deadline = Deadline.objects.create(
            matter=matter,
            title=title,
            nominal_date=nominal_date,
            effective_date=rolled.date,
            skipped=[cls._skipped_snapshot(day) for day in rolled.skipped],
        )
        Reminder.objects.bulk_create(
            Reminder(
                deadline=deadline,
                recipient_id=recipient_id,
                offset_days=offset_days,
                send_at=cls._send_at(calendar.working_days_before(rolled.date, offset_days)),
            )
            for recipient_id in matter.memberships.values_list("user_id", flat=True)
            for offset_days in settings.REMINDER_OFFSET_DAYS
        )
        return deadline

    @classmethod
    @transaction.atomic
    def update_deadline(
        cls,
        *,
        deadline: Deadline,
        title: str | None = None,
        status: str | None = None,
        nominal_date: datetime.date | None = None,
    ) -> Deadline:
        """Change the title, or cancel the deadline. A field that is None stays as it is."""
        if deadline.status == DeadlineStatus.CANCELLED:
            raise DeadlineCancelledError("A cancelled deadline cannot change.")
        if nominal_date is not None and nominal_date != deadline.nominal_date:
            raise DeadlineDateFixedError("To move a deadline, cancel it and create a new deadline.")
        if title is not None:
            deadline.title = title
            deadline.save(update_fields=["title"])
        if status == DeadlineStatus.CANCELLED:
            cls.cancel_deadline(deadline=deadline)
        return deadline

    @classmethod
    @transaction.atomic
    def cancel_deadline(cls, *, deadline: Deadline) -> Deadline:
        """Cancel the deadline and its unsent reminders. Sent reminders stay as they are."""
        deadline.status = DeadlineStatus.CANCELLED
        deadline.save(update_fields=["status"])
        deadline.reminders.filter(status=ReminderStatus.SCHEDULED).update(
            status=ReminderStatus.CANCELLED
        )
        return deadline

    @classmethod
    def _calendar_for(cls, jurisdiction: str) -> WorkingDayCalendar:
        """Build the working-day calendar of one jurisdiction from the stored bank holidays."""
        holidays = BankHoliday.objects.for_division(jurisdiction).values_list("date", "title")
        return WorkingDayCalendar(division=jurisdiction, holidays=dict(holidays))

    @classmethod
    def _skipped_snapshot(cls, day: SkippedDay) -> dict[str, Any]:
        """Turn a skipped day into the JSON that the deadline stores."""
        return {"date": day.date.isoformat(), "reason": day.reason, "holiday": day.holiday}

    @classmethod
    def _send_at(cls, day: datetime.date) -> datetime.datetime:
        """Return the send time on `day` in the firm's time zone, as UTC."""
        local = datetime.datetime.combine(
            day, settings.REMINDER_SEND_TIME, tzinfo=ZoneInfo(settings.FIRM_TIME_ZONE)
        )
        return local.astimezone(datetime.UTC)
