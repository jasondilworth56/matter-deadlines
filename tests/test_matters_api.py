from collections.abc import Callable
from typing import Any

import pytest
from pytest_django import DjangoAssertNumQueries
from rest_framework.test import APIClient

from accounts.models import User
from matters.models import Matter

MATTERS_URL = "/api/matters/"


@pytest.fixture
def priya(db: None) -> User:
    """An associate who creates matters."""
    return User.objects.create_user(username="priya")


@pytest.fixture
def tom(db: None) -> User:
    """A paralegal whom Priya adds to her matters."""
    return User.objects.create_user(username="tom")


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


def matter_body(**overrides: Any) -> dict[str, Any]:
    """A valid create body for the Christmas scenario matter."""
    return {
        "reference": "HF-2026-0142",
        "title": "Acme Ltd v Northwind plc",
        "jurisdiction": "england-and-wales",
        "members": [],
        **overrides,
    }


def create_matter(client: APIClient, **overrides: Any) -> dict[str, Any]:
    """Create a matter through the API and return the response body."""
    response = client.post(MATTERS_URL, matter_body(**overrides), format="json")
    assert response.status_code == 201, response.json()
    return response.json()


def test_creating_a_matter_makes_the_creator_owner_and_listed_users_members(
    priya: User, tom: User, client_for: Callable[[User], APIClient]
) -> None:
    """The creator becomes owner, and each listed user becomes a member."""
    body = create_matter(client_for(priya), members=[str(tom.id)])

    assert body["reference"] == "HF-2026-0142"
    assert body["status"] == "open"
    assert sorted(body["members"], key=lambda member: member["role"]) == [
        {"user": str(tom.id), "role": "member"},
        {"user": str(priya.id), "role": "owner"},
    ]


def test_a_non_member_gets_404_for_a_matter(
    priya: User, outsider: User, client_for: Callable[[User], APIClient]
) -> None:
    """A matter is invisible to a user who is not a member, so it reads as not found."""
    matter = create_matter(client_for(priya))
    outsider_client = client_for(outsider)

    assert outsider_client.get(f"{MATTERS_URL}{matter['id']}/").status_code == 404
    assert outsider_client.patch(f"{MATTERS_URL}{matter['id']}/", {"title": "x"}).status_code == (
        404
    )
    assert outsider_client.get(MATTERS_URL).json()["results"] == []


def test_matter_list_runs_a_fixed_number_of_queries(
    priya: User,
    tom: User,
    client_for: Callable[[User], APIClient],
    django_assert_num_queries: DjangoAssertNumQueries,
) -> None:
    """Members load in one query for the whole page, so more matters add no queries."""
    priya_client = client_for(priya)
    for number in range(5):
        create_matter(priya_client, reference=f"HF-2026-{number:04}", members=[str(tom.id)])

    with django_assert_num_queries(2):
        response = priya_client.get(MATTERS_URL)

    assert len(response.json()["results"]) == 5


def test_a_reference_that_is_in_use_returns_422(
    priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """Two matters cannot share a reference."""
    priya_client = client_for(priya)
    create_matter(priya_client)

    response = priya_client.post(MATTERS_URL, matter_body(), format="json")

    assert response.status_code == 422
    assert response.json()["type"].endswith("/reference-in-use")
    assert Matter.objects.count() == 1


def test_an_unknown_member_returns_422_and_creates_nothing(
    priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """A member UUID that matches no user stops the whole create."""
    unknown_id = "3f0d8c1a-6b2e-4f7a-9d15-8e2c4b7a1f03"

    response = client_for(priya).post(MATTERS_URL, matter_body(members=[unknown_id]), format="json")

    assert response.status_code == 422
    assert response.json()["type"].endswith("/unknown-users")
    assert unknown_id in response.json()["detail"]
    assert Matter.objects.count() == 0


def test_a_member_can_change_the_title_and_status(
    priya: User, tom: User, client_for: Callable[[User], APIClient]
) -> None:
    """Any member, not only the owner, can update a matter."""
    matter = create_matter(client_for(priya), members=[str(tom.id)])

    response = client_for(tom).patch(
        f"{MATTERS_URL}{matter['id']}/", {"title": "Acme v Northwind", "status": "closed"}
    )

    assert response.status_code == 200
    assert response.json()["title"] == "Acme v Northwind"
    assert response.json()["status"] == "closed"


def test_matter_list_filters_by_status_and_jurisdiction(
    priya: User, client_for: Callable[[User], APIClient]
) -> None:
    """The status and jurisdiction filters narrow the list."""
    priya_client = client_for(priya)
    create_matter(priya_client, reference="HF-1")
    create_matter(priya_client, reference="HF-2", jurisdiction="scotland")

    response = priya_client.get(MATTERS_URL, {"status": "open", "jurisdiction": "scotland"})

    assert [matter["reference"] for matter in response.json()["results"]] == ["HF-2"]
