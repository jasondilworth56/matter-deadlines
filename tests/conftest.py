import datetime
from collections.abc import Callable

import pytest
from rest_framework.test import APIClient

from accounts.models import User

CHRISTMAS_SCENARIO_NOW = datetime.datetime(2026, 12, 10, 10, 0, tzinfo=datetime.UTC)


@pytest.fixture
def priya(db: None) -> User:
    """An associate who creates matters."""
    return User.objects.create_user(username="priya", email="priya@harrowfinch.example")


@pytest.fixture
def tom(db: None) -> User:
    """A paralegal whom Priya adds to her matters."""
    return User.objects.create_user(username="tom", email="tom@harrowfinch.example")


@pytest.fixture
def outsider(db: None) -> User:
    """A user who is a member of no matter."""
    return User.objects.create_user(username="martin")


@pytest.fixture
def client_for() -> Callable[[User], APIClient]:
    """Return an API client signed in as the given user."""

    def make_client(user: User) -> APIClient:
        client = APIClient()
        client.force_authenticate(user)
        return client

    return make_client


@pytest.fixture(autouse=True)
def christmas_scenario_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fix the clock at 10 Dec 2026, so the scenario dates stay in the future."""
    monkeypatch.setattr("django.utils.timezone.now", lambda: CHRISTMAS_SCENARIO_NOW)
