from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_GET

from .health import HealthCheck


@require_GET
def healthz(request: HttpRequest) -> JsonResponse:
    """Report whether the database and the broker answer. No auth."""
    checks = HealthCheck.run()
    healthy = all(result == "ok" for result in checks.values())
    return JsonResponse(
        {"status": "ok" if healthy else "error", "checks": checks},
        status=200 if healthy else 503,
    )
