from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    WinupdDashboardView,
    WinupdIngestView,
    WinupdItemViewSet,
    WinupdStateViewSet,
)

router = DefaultRouter()
router.register(r"machines", WinupdStateViewSet, basename="winupdmachine")
router.register(r"items", WinupdItemViewSet, basename="winupditem")

urlpatterns = [
    # custom action paths must be registered BEFORE the router include:
    # the router detail route would otherwise swallow them
    path("dashboard/", WinupdDashboardView.as_view(), name="winupdate-dashboard"),
    path("ingest/", WinupdIngestView.as_view(), name="winupdate-ingest"),
    path("", include(router.urls)),
]
