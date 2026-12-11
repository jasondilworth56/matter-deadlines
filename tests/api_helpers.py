from typing import Any

from rest_framework.test import APIClient

MATTERS_URL = "/api/matters/"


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
