from typing import Literal

from django.db import OperationalError, connection
from kombu.exceptions import OperationalError as BrokerError

from .celery import app as celery_app

CheckResult = Literal["ok", "error"]


class HealthCheck:
    """Checks that the services the API depends on answer."""

    @classmethod
    def run(cls) -> dict[str, CheckResult]:
        """Return the result of each check, keyed by the service name."""
        return {"database": cls._check_database(), "broker": cls._check_broker()}

    @classmethod
    def _check_database(cls) -> CheckResult:
        """Run a trivial query on the default database."""
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except OperationalError:
            return "error"
        return "ok"

    @classmethod
    def _check_broker(cls) -> CheckResult:
        """Open one connection to the Celery broker, with no retry."""
        try:
            with celery_app.connection_for_read() as broker:
                broker.ensure_connection(max_retries=1)
        except BrokerError:
            return "error"
        return "ok"
