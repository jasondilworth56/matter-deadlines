import datetime
import logging
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from calendars.models import Division
from deadlines.errors import DeadlineInPastError
from deadlines.models import Reminder, ReminderStatus
from deadlines.services import DeadlineService
from deliveries.models import Delivery, DeliveryStatus
from matters.models import Matter
from matters.services import MatterService

logger = logging.getLogger(__name__)

PERSONAS = {
    "tom": ("Tom", "Paralegal, London"),
    "priya": ("Priya", "Associate solicitor, London"),
    "fiona": ("Fiona", "Supervising partner, Edinburgh"),
    "martin": ("Martin", "Risk and compliance manager"),
    "dev": ("Dev", "Platform engineer"),
}
SCENARIO_DATE = datetime.date(2027, 1, 1)
BULK_MEMBERS = ("bulk-1", "bulk-2", "bulk-3")
BULK_DEADLINES_PER_MATTER = 5


class DemoSeedService:
    """Creates the demo personas, the Christmas scenario and bulk rows, in demo mode only."""

    @classmethod
    def seed_demo(cls) -> str:
        """Create the personas and the two scenario matters, skipping what exists already."""
        if not settings.DEMO_MODE:
            return "Demo mode is off, so the seed did nothing."
        users = cls._personas()
        created = []
        for reference, title, jurisdiction, members in (
            (
                "HF-2026-0142",
                "Acme Ltd v Northwind plc",
                Division.ENGLAND_AND_WALES,
                ("priya", "tom"),
            ),
            (
                "HF-2026-0158",
                "Clyde Marine Ltd v Firth Logistics plc",
                Division.SCOTLAND,
                ("priya",),
            ),
        ):
            if Matter.objects.filter(reference=reference).exists():
                continue
            with transaction.atomic():
                matter = MatterService.create_matter(
                    owner=users["fiona"],
                    reference=reference,
                    title=title,
                    jurisdiction=jurisdiction,
                    member_ids=[users[username].id for username in members],
                )
                cls._add_scenario_deadline(matter)
            created.append(reference)
        if not created:
            return "The demo data is already in place."
        return f"Seeded the demo personas and the matters {', '.join(created)}."

    @classmethod
    def seed_bulk(cls, *, matter_count: int) -> str:
        """Add matters with deadlines and finished deliveries, so query plans see real volume."""
        if not settings.DEMO_MODE:
            return "Demo mode is off, so the seed did nothing."
        members = [
            User.objects.get_or_create(username=name, defaults={"email": f"{name}@example.test"})[0]
            for name in BULK_MEMBERS
        ]
        first_number = Matter.objects.filter(reference__startswith="BULK-").count()
        today = timezone.localdate(timezone=ZoneInfo(settings.FIRM_TIME_ZONE))
        divisions = list(Division)
        for number in range(first_number, first_number + matter_count):
            with transaction.atomic():
                matter = MatterService.create_matter(
                    owner=members[0],
                    reference=f"BULK-{number:06}",
                    title=f"Bulk matter {number}",
                    jurisdiction=divisions[number % len(divisions)],
                    member_ids=[member.id for member in members[1:]],
                )
                cls._add_bulk_deadlines(matter, number, today)
        return f"Added {matter_count} bulk matters."

    @classmethod
    def _personas(cls) -> dict[str, User]:
        """Return the five personas. A new one gets the demo password, and one that exists stays."""
        personas = {}
        for username, (first_name, role) in PERSONAS.items():
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "email": f"{username}@harrowfinch.example",
                    "first_name": first_name,
                    "last_name": f"({role})",
                },
            )
            if created:
                user.set_password(settings.DEMO_PASSWORD)
                user.save(update_fields=["password"])
            personas[username] = user
        return personas

    @classmethod
    def _add_scenario_deadline(cls, matter: Matter) -> None:
        """Add the New Year filing deadline, unless that date has already passed."""
        try:
            DeadlineService.create_deadline(
                matter=matter, title="File defence", nominal_date=SCENARIO_DATE
            )
        except DeadlineInPastError:
            logger.warning("%s is in the past, so %s has no deadline.", SCENARIO_DATE, matter)

    @classmethod
    def _add_bulk_deadlines(cls, matter: Matter, number: int, today: datetime.date) -> None:
        """Add deadlines over the next two years. Cancel some, and mark 5-day reminders sent."""
        for index in range(BULK_DEADLINES_PER_MATTER):
            spread_days = 20 + (number * BULK_DEADLINES_PER_MATTER + index) * 37 % 700
            deadline = DeadlineService.create_deadline(
                matter=matter,
                title=f"Bulk deadline {index}",
                nominal_date=today + datetime.timedelta(days=spread_days),
            )
            if index == 0:
                DeadlineService.cancel_deadline(deadline=deadline)
        sent = list(
            Reminder.objects.filter(
                deadline__matter=matter, offset_days=5, status=ReminderStatus.SCHEDULED
            ).select_related("recipient")
        )
        Delivery.objects.bulk_create(
            Delivery(
                reminder=reminder,
                idempotency_key=reminder.id,
                status=DeliveryStatus.DELIVERED,
                attempts=1,
                provider_message_id=f"msg_bulk_{reminder.id.hex}",
                to_address=reminder.recipient.email,
                subject="Bulk demo reminder",
                body="A bulk demo row for the query plans.",
            )
            for reminder in sent
        )
        Reminder.objects.filter(id__in=[reminder.id for reminder in sent]).update(
            status=ReminderStatus.DISPATCHED
        )
