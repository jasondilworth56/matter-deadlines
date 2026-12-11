"""The one exception handler. It turns every API error into RFC 9457 Problem Details."""

from http import HTTPStatus
from typing import Any, cast

from django.conf import settings
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from .errors import DomainError


def problem_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    """Return a Problem Details response, or None to let Django handle a server error."""
    instance = context["request"].path

    if isinstance(exc, DomainError):
        return ProblemDetails.response(
            problem_type=ProblemDetails.type_uri(exc.problem_type),
            title=exc.title,
            status=exc.status,
            detail=str(exc),
            instance=instance,
        )

    drf_response = drf_exception_handler(exc, context)
    if drf_response is None:
        return None

    if isinstance(exc, ValidationError):
        response = ProblemDetails.response(
            problem_type=ProblemDetails.type_uri("validation-error"),
            title="Invalid request",
            status=HTTPStatus.UNPROCESSABLE_CONTENT,
            detail="One or more fields are invalid.",
            instance=instance,
            errors=ProblemDetails.field_errors(exc.detail),
        )
    else:
        status = HTTPStatus(drf_response.status_code)
        response = ProblemDetails.response(
            problem_type="about:blank",
            title=status.phrase,
            status=status,
            detail=str(cast(dict[str, Any], drf_response.data)["detail"]),
            instance=instance,
        )

    for header in ("WWW-Authenticate", "Retry-After", "Allow"):
        if header in drf_response:
            response[header] = drf_response[header]
    return response


class ProblemDetails:
    """Builds RFC 9457 Problem Details responses."""

    CONTENT_TYPE = "application/problem+json"

    @classmethod
    def type_uri(cls, slug: str) -> str:
        """Return the full problem type URI for a slug, such as `validation-error`."""
        return f"{settings.PROBLEM_TYPE_BASE_URL.rstrip('/')}/{slug}"

    @classmethod
    def response(
        cls,
        *,
        problem_type: str,
        title: str,
        status: int,
        detail: str,
        instance: str,
        errors: list[dict[str, str]] | None = None,
    ) -> Response:
        """Build one Problem Details response. `errors` appears only when it is given."""
        body: dict[str, Any] = {
            "type": problem_type,
            "title": title,
            "status": int(status),
            "detail": detail,
            "instance": instance,
        }
        if errors is not None:
            body["errors"] = errors
        return Response(body, status=status, content_type=cls.CONTENT_TYPE)

    @classmethod
    def field_errors(cls, detail: Any, path: str = "") -> list[dict[str, str]]:
        """Flatten DRF's nested error detail into a list of field and message pairs."""
        if isinstance(detail, dict):
            children = [(str(key), value) for key, value in detail.items()]
        elif isinstance(detail, list) and not all(isinstance(item, str) for item in detail):
            children = [(str(index), item) for index, item in enumerate(detail)]
        elif isinstance(detail, list):
            return [{"field": path, "message": str(message)} for message in detail]
        else:
            return [{"field": path, "message": str(detail)}]

        errors: list[dict[str, str]] = []
        for name, child in children:
            child_path = f"{path}.{name}" if path else name
            errors.extend(cls.field_errors(child, child_path))
        return errors
