"""Django settings for matter_deadlines.

Every value that changes between deployments comes from the environment.
"""

import datetime
import os
from pathlib import Path

from celery.schedules import crontab
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

# Dev-only secrets carry this marker, like the keys that `startproject` generates.
DEV_SECRET_MARKER = "insecure"


def require_env(name: str) -> str:
    """Return the environment variable, or stop startup if it is missing or empty."""
    value = os.environ.get(name, "")
    if not value:
        raise ImproperlyConfigured(f"Set the {name} environment variable.")
    return value


def require_secret(name: str, *, debug: bool) -> str:
    """Return a required secret, and refuse a dev-only value when debug is off."""
    value = require_env(name)
    if not debug and DEV_SECRET_MARKER in value:
        raise ImproperlyConfigured(
            f"{name} is a dev-only value. Set a real secret when DEBUG is False."
        )
    return value


DEBUG = os.environ.get("DEBUG", "False") == "True"
SECRET_KEY = require_secret("SECRET_KEY", debug=DEBUG)
ALLOWED_HOSTS = [host for host in os.environ.get("ALLOWED_HOSTS", "").split(",") if host]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework.authtoken",
    "drf_spectacular",
    "drf_spectacular_sidecar",
    "accounts",
    "matters",
    "deadlines",
    "deliveries",
    "calendars",
    "demo",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "matter_deadlines.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
    }
]

STATIC_URL = "static/"

WSGI_APPLICATION = "matter_deadlines.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": require_env("POSTGRES_DB"),
        "USER": require_env("POSTGRES_USER"),
        "PASSWORD": require_env("POSTGRES_PASSWORD"),
        "HOST": require_env("POSTGRES_HOST"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }
}

CELERY_BROKER_URL = require_env("CELERY_BROKER_URL")
CELERY_BEAT_SCHEDULE = {
    "sync-bank-holidays": {
        "task": "calendars.tasks.sync_bank_holidays",
        "schedule": crontab(hour=3, minute=0),
    },
    "dispatch-due-reminders": {
        "task": "deliveries.tasks.dispatch_due_reminders",
        "schedule": 60.0,
    },
    "requeue-stuck-deliveries": {
        "task": "deliveries.tasks.requeue_stuck_deliveries",
        "schedule": 300.0,
    },
}

PROBLEM_TYPE_BASE_URL = require_env("PROBLEM_TYPE_BASE_URL")

PROVIDER_BASE_URL = require_env("PROVIDER_BASE_URL")
PROVIDER_API_KEY = require_secret("PROVIDER_API_KEY", debug=DEBUG)
WEBHOOK_SECRET = require_secret("WEBHOOK_SECRET", debug=DEBUG)

DEMO_MODE = os.environ.get("DEMO_MODE", "False") == "True"
DEMO_PASSWORD = require_env("DEMO_PASSWORD") if DEMO_MODE else ""

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

FIRM_TIME_ZONE = "Europe/London"
REMINDER_SEND_TIME = datetime.time(9, 0)
REMINDER_OFFSET_DAYS = (5, 1, 0)

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.TokenAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PAGINATION_CLASS": "matter_deadlines.pagination.CreatedAtCursorPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "matter_deadlines.problems.problem_exception_handler",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "matter-deadlines API",
    "DESCRIPTION": "Legal matter deadlines, rolled to UK working days, with reminders sent once.",
    "VERSION": "0.1.0",
    "SWAGGER_UI_DIST": "SIDECAR",
    "SWAGGER_UI_FAVICON_HREF": "SIDECAR",
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
