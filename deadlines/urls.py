from django.urls import path

from .views import DeadlineDetailView, MatterDeadlineListView

urlpatterns = [
    path(
        "matters/<uuid:matter_id>/deadlines/",
        MatterDeadlineListView.as_view(),
        name="matter-deadline-list",
    ),
    path("deadlines/<uuid:pk>/", DeadlineDetailView.as_view(), name="deadline-detail"),
]
