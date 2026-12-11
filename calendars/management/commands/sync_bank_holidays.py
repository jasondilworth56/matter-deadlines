from typing import Any

from django.core.management.base import BaseCommand

from calendars.services import BankHolidaySyncService


class Command(BaseCommand):
    """Refresh the bank holidays from GOV.UK. Compose runs it once at startup."""

    help = "Fetch the GOV.UK bank holidays and store them. A failure keeps the current data."

    def handle(self, *args: Any, **options: Any) -> None:
        """Run the sync."""
        BankHolidaySyncService.sync_bank_holidays()
