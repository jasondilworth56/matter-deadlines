import pytest
from django.db import OperationalError, connection
from django.test import Client


@pytest.mark.django_db
def test_healthz_returns_200_when_the_database_and_broker_answer(client: Client) -> None:
    """A healthy stack reports ok for every check."""
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok", "broker": "ok"}}


@pytest.mark.django_db
def test_healthz_returns_503_when_the_database_check_fails(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A database that refuses connections makes the health check fail."""

    def refuse_connection() -> None:
        raise OperationalError("connection refused")

    monkeypatch.setattr(connection, "cursor", refuse_connection)

    response = client.get("/healthz")

    assert response.status_code == 503
    assert response.json() == {
        "status": "error",
        "checks": {"database": "error", "broker": "ok"},
    }
