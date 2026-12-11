from django.urls import path

from .views import DemoTokenView

urlpatterns = [
    path("auth/token/", DemoTokenView.as_view(), name="demo-token"),
]
