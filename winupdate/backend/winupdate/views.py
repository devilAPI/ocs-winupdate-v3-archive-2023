"""DRF endpoints for the winupdate extension, mounted at /api/winupdate/."""

import logging

from asset.inventory_base.models import InventoryBase
from django.db.models import Count, Q
from rest_framework import viewsets
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.response import Response
from rest_framework.views import APIView

from permission.permissions import DefaultModelPermissions

from .ingestion import assets_with_section, ingest_all_stale, ingest_asset, ingest_if_stale
from .models import WinupdItem, WinupdState
from .serializers import WinupdItemSerializer, WinupdStateSerializer

logger = logging.getLogger("extensions.winupdate")


class WinupdStateViewSet(viewsets.ReadOnlyModelViewSet):
    """Per-machine Windows Update state (read-only; refreshed by the agent)."""

    queryset = WinupdState.objects.select_related("asset").all()
    serializer_class = WinupdStateSerializer
    permission_classes = [DefaultModelPermissions]
    filter_backends = [OrderingFilter]
    ordering_fields = ["asset_name", "last_search", "last_install", "last_scan"]
    search_fields = ["asset__name"]

    def get_queryset(self):
        qs = super().get_queryset()
        asset = self.request.query_params.get("asset")
        if asset:
            qs = qs.filter(asset_id=asset)
        return qs

    def list(self, request, *args, **kwargs):
        # lazy, staleness-gated refresh: cheap no-op for unchanged machines
        for asset in assets_with_section():
            try:
                ingest_if_stale(asset)
            except Exception:
                logger.exception("winupdate lazy ingest failed for asset %s", asset.id)
        return super().list(request, *args, **kwargs)


class WinupdItemViewSet(viewsets.ReadOnlyModelViewSet):
    """Windows Update history entries across all machines."""

    queryset = WinupdItem.objects.select_related("asset").all()
    serializer_class = WinupdItemSerializer
    permission_classes = [DefaultModelPermissions]
    filter_backends = [OrderingFilter, SearchFilter]
    ordering_fields = ["kb", "date", "status", "asset_name"]
    search_fields = ["kb", "title", "description", "asset__name"]

    def get_queryset(self):
        qs = super().get_queryset()
        params = self.request.query_params
        asset = params.get("asset")
        if asset:
            qs = qs.filter(asset_id=asset)
        status = params.get("status")
        if status:
            qs = qs.filter(status__iexact=status)
        source = params.get("source")
        if source:
            qs = qs.filter(source__iexact=source)
        kb = params.get("kb")
        if kb:
            qs = qs.filter(kb__iexact=kb)
        return qs


class WinupdDashboardView(APIView):
    """Aggregate dashboard: machine states, status distribution, recent items."""

    permission_classes = [DefaultModelPermissions]

    def get_queryset(self):
        return WinupdState.objects.all()

    def get(self, request):
        # lazily sync the stored template-section data into our tables
        try:
            ingest_all_stale()
        except Exception:
            logger.exception("winupdate dashboard ingestion sweep failed")

        states = list(
            WinupdState.objects.select_related("asset").all()
        )
        status_counts = dict(
            WinupdItem.objects.values_list("status")
            .annotate(n=Count("id"))
            .values_list("status", "n")
        )
        recent_failed = WinupdItem.objects.filter(
            Q(status__iexact="Failed") | Q(status__iexact="Aborted")
        ).select_related("asset").order_by("-date")[:20]

        machines = [
            {
                "asset": s.asset_id,
                "asset_name": s.asset.name,
                "last_search": s.last_search,
                "last_install": s.last_install,
                "pending_reboot": s.pending_reboot,
                "service_state": s.service_state,
                "history_count": s.history_count,
                "failed_count": s.failed_count,
                "last_scan": s.last_scan,
            }
            for s in states
        ]
        return Response(
            {
                "machines": machines,
                "machine_count": len(states),
                "reboot_pending_count": sum(
                    1 for s in states if s.pending_reboot
                ),
                "status_counts": status_counts,
                "recent_failed": WinupdItemSerializer(recent_failed, many=True).data,
            }
        )


class WinupdIngestView(APIView):
    """Force ingestion of an asset's WinUpd section (admin/debug helper)."""

    permission_classes = [DefaultModelPermissions]

    def get_queryset(self):
        return WinupdState.objects.all()

    def post(self, request):
        asset_id = request.data.get("asset")
        asset = InventoryBase.objects.filter(id=asset_id).first()
        if not asset:
            return Response({"asset": ["not found"]}, 404)
        state = ingest_asset(asset)
        return Response(WinupdStateSerializer(state).data)
