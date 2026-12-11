from celery import shared_task

from .services import BankHolidaySyncService


@shared_task
def sync_bank_holidays() -> None:
    """Refresh the bank holidays from GOV.UK."""
    BankHolidaySyncService.sync_bank_holidays()
