from django.urls import URLPattern, URLResolver, path

from .views import healthz

urlpatterns: list[URLPattern | URLResolver] = [
    path("healthz", healthz),
]
