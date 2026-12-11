from django.urls import path

from .views import MatterDetailView, MatterListView

urlpatterns = [
    path("matters/", MatterListView.as_view(), name="matter-list"),
    path("matters/<uuid:pk>/", MatterDetailView.as_view(), name="matter-detail"),
]
