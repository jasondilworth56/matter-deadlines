from django.urls import path

from .views import NextWorkingDayView

urlpatterns = [
    path("calendar/next-working-day/", NextWorkingDayView.as_view(), name="next-working-day"),
]
