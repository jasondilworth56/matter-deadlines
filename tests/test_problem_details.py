import pytest
from pytest_django import Settings
from rest_framework.test import APIClient

pytestmark = pytest.mark.urls("tests.problem_urls")

PROBLEM_JSON = "application/problem+json"


@pytest.fixture(autouse=True)
def problem_type_base_url(settings: Settings) -> None:
    """Fix the base URL, so the tests prove that the setting builds the problem type."""
    settings.PROBLEM_TYPE_BASE_URL = "https://problems.test/"


@pytest.fixture
def api_client() -> APIClient:
    """An API client with no credentials."""
    return APIClient()


def test_invalid_body_returns_422_problem_with_field_errors(api_client: APIClient) -> None:
    """A serializer failure becomes a 422 Problem Details response that lists each field."""
    response = api_client.post("/validation/", {}, format="json")

    assert response.status_code == 422
    assert response["Content-Type"] == PROBLEM_JSON
    assert response.json() == {
        "type": "https://problems.test/validation-error",
        "title": "Invalid request",
        "status": 422,
        "detail": "One or more fields are invalid.",
        "instance": "/validation/",
        "errors": [{"field": "title", "message": "This field is required."}],
    }


def test_nested_field_errors_use_dotted_paths(api_client: APIClient) -> None:
    """An error inside a nested list item names its field by a dotted path."""
    body = {"reference": "HF-2026-0142", "members": [{"user": "not-a-uuid"}, {}]}

    response = api_client.post("/nested-validation/", body, format="json")

    assert response.status_code == 422
    assert response.json()["errors"] == [
        {"field": "members.0.user", "message": "Must be a valid UUID."},
        {"field": "members.1.user", "message": "This field is required."},
    ]


@pytest.mark.django_db
def test_missing_token_returns_401_problem(api_client: APIClient) -> None:
    """A request with no token becomes a 401 Problem Details response with a token challenge."""
    response = api_client.get("/protected/")

    assert response.status_code == 401
    assert response["Content-Type"] == PROBLEM_JSON
    assert response["WWW-Authenticate"] == "Token"
    assert response.json() == {
        "type": "about:blank",
        "title": "Unauthorized",
        "status": 401,
        "detail": "Authentication credentials were not provided.",
        "instance": "/protected/",
    }


def test_missing_object_returns_404_problem(api_client: APIClient) -> None:
    """Django's Http404 becomes a 404 Problem Details response."""
    response = api_client.get("/missing/")

    assert response.status_code == 404
    assert response["Content-Type"] == PROBLEM_JSON
    assert response.json() == {
        "type": "about:blank",
        "title": "Not Found",
        "status": 404,
        "detail": "Not found.",
        "instance": "/missing/",
    }


def test_domain_error_from_a_service_returns_its_declared_problem(api_client: APIClient) -> None:
    """A DomainError subclass sets the type, title and status of the response."""
    response = api_client.post("/domain-error/")

    assert response.status_code == 409
    assert response["Content-Type"] == PROBLEM_JSON
    assert response.json() == {
        "type": "https://problems.test/matter-closed",
        "title": "Matter is closed",
        "status": 409,
        "detail": "Matter HF-2026-0142 is closed.",
        "instance": "/domain-error/",
    }
