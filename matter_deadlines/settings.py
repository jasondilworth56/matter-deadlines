"""Django settings for matter_deadlines. Every value comes from the environment."""

import os
from pathlib import Path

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
    "rest_framework",
    "accounts",
    "matters",
    "deadlines",
    "deliveries",
    "calendars",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "matter_deadlines.urls"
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
