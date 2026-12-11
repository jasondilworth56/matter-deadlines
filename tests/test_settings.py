import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEV_SECRET_KEY = "django-insecure-dev-only-secret-key"
REAL_SECRET_KEY = "a3f9c1d27b8e4f6a9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f"


def run_django_check(**env_overrides: str) -> subprocess.CompletedProcess[str]:
    """Run `manage.py check` in a fresh process with only the given settings env."""
    env = {
        "PATH": os.environ["PATH"],
        "POSTGRES_DB": "matter_deadlines",
        "POSTGRES_USER": "matter_deadlines",
        "POSTGRES_PASSWORD": "unused-by-check",
        "POSTGRES_HOST": "localhost",
        "CELERY_BROKER_URL": "redis://localhost:6379/0",
        "PROBLEM_TYPE_BASE_URL": "http://localhost:8000/problems/",
        "PROVIDER_BASE_URL": "http://localhost:8080",
        "PROVIDER_API_KEY": "test-provider-key",
        "WEBHOOK_SECRET": "whsec_dGVzdC13ZWJob29rLXNlY3JldA==",
        "ALLOWED_HOSTS": "localhost",
        **env_overrides,
    }
    return subprocess.run(
        [sys.executable, "manage.py", "check"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_settings_refuse_to_start_with_a_dev_secret_key_when_debug_is_off() -> None:
    """A dev-only SECRET_KEY stops Django from starting in production mode."""
    result = run_django_check(DEBUG="False", SECRET_KEY=DEV_SECRET_KEY)

    assert result.returncode != 0
    assert "SECRET_KEY" in result.stderr
    assert "ImproperlyConfigured" in result.stderr


def test_settings_accept_a_dev_secret_key_when_debug_is_on() -> None:
    """The dev-only SECRET_KEY is allowed in debug mode, so local runs need no real secret."""
    result = run_django_check(DEBUG="True", SECRET_KEY=DEV_SECRET_KEY)

    assert result.returncode == 0, result.stderr


def test_settings_accept_a_real_secret_key_when_debug_is_off() -> None:
    """A secret without the dev marker passes the guard in production mode."""
    result = run_django_check(DEBUG="False", SECRET_KEY=REAL_SECRET_KEY)

    assert result.returncode == 0, result.stderr


def test_settings_refuse_to_start_when_a_required_variable_is_missing() -> None:
    """A missing required variable stops Django and names that variable."""
    result = run_django_check(DEBUG="True")

    assert result.returncode != 0
    assert "SECRET_KEY" in result.stderr
    assert "ImproperlyConfigured" in result.stderr


def test_settings_refuse_a_dev_provider_key_when_debug_is_off() -> None:
    """The compose provider key is dev-only, so production mode refuses it."""
    result = run_django_check(
        DEBUG="False",
        SECRET_KEY=REAL_SECRET_KEY,
        PROVIDER_API_KEY="insecure-dev-only-provider-key",
    )

    assert result.returncode != 0
    assert "PROVIDER_API_KEY" in result.stderr


def test_settings_refuse_a_dev_webhook_secret_when_debug_is_off() -> None:
    """The compose webhook secret is dev-only, so production mode refuses it."""
    result = run_django_check(
        DEBUG="False",
        SECRET_KEY=REAL_SECRET_KEY,
        WEBHOOK_SECRET="whsec_insecureDevOnlyWebhookSecretKey0",
    )

    assert result.returncode != 0
    assert "WEBHOOK_SECRET" in result.stderr
