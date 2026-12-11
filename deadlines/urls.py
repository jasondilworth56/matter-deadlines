from django.urls import path

from .views import DeadlineDetailView, DeadlineReminderListView, MatterDeadlineListView

urlpatterns = [
    path(
        "matters/<uuid:matter_id>/deadlines/",
        MatterDeadlineListView.as_view(),
        name="matter-deadline-list",
    ),
    path("deadlines/<uuid:pk>/", DeadlineDetailView.as_view(), name="deadline-detail"),
    path(
        "deadlines/<uuid:deadline_id>/reminders/",
        DeadlineReminderListView.as_view(),
        name="deadline-reminder-list",
    ),
]
