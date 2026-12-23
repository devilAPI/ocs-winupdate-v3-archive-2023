"""DRF endpoints for the winupdate extension, mounted at /api/winupdate/."""

import logging

from asset.inventory_base.models import InventoryBase
from asset.inventory_base.scope import AssetScopeMixin, visible_asset_ids_for
from django.db.models import Count, Q
from rest_framework import viewsets
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.response import Response
from rest_framework.views import APIView

from permission.permissions import DefaultModelPermissions

from .ingestion import assets_with_section, ingest_asset, ingest_if_stale
from .models import WinupdItem, WinupdState
from .serializers import WinupdItemSerializer, WinupdStateSerializer

logger = logging.getLogger("extensions.winupdate")


def _asset_is_visible(request, asset):
    visible = visible_asset_ids_for(request)
    if visible is None:
        return True
    return visible.filter(pk=asset.id).exists()


def _visible_assets_with_section(request):
    """assets_with_section() intersected with the user's visible assets.

    Unrestricted users (None scope) see the full set.
    """
    assets = assets_with_section()
    visible = visible_asset_ids_for(request)
    if visible is None:
        return assets
    return assets.filter(id__in=visible)


class WinupdStateViewSet(AssetScopeMixin, viewsets.ReadOnlyModelViewSet):
    """Per-machine Windows Update state (read-only; refreshed by the agent).

    AssetScopeMixin restricts the queryset to the machines the requesting
    user may see (core per-asset authorization)."""

    asset_scope_field = "asset"
    queryset = WinupdState.objects.select_related("asset").all()
    serializer_class = WinupdStateSerializer
    permission_classes = [DefaultModelPermissions]
    filter_backends = [OrderingFilter]
    ordering_fields = ["asset_name", "last_search", "last_install", "last_scan"]
    search_fields = ["asset__name"]

    def get_queryset(self):
        qs = super().get_queryset()
        asset = str(self.request.query_params.get("asset") or "").strip()
        # guard: a non-numeric asset value would raise ValueError -> 500
        if asset.isdigit():
            qs = qs.filter(asset_id=asset)
        return qs

    def list(self, request, *args, **kwargs):
        # lazy, staleness-gated refresh: cheap no-op for unchanged machines.
        # Scoped: a restricted user only ever triggers ingestion work on
        # machines they may see.
        for asset in _visible_assets_with_section(request):
            try:
                ingest_if_stale(asset)
            except Exception:
                logger.exception("winupdate lazy ingest failed for asset %s", asset.id)
        return super().list(request, *args, **kwargs)


class WinupdItemViewSet(AssetScopeMixin, viewsets.ReadOnlyModelViewSet):
    """Windows Update history entries across all machines.

    AssetScopeMixin restricts the queryset to the machines the requesting
    user may see (core per-asset authorization)."""

    asset_scope_field = "asset"
    queryset = WinupdItem.objects.select_related("asset").all()
    serializer_class = WinupdItemSerializer
    permission_classes = [DefaultModelPermissions]
    filter_backends = [OrderingFilter, SearchFilter]
    ordering_fields = ["kb", "date", "status", "asset_name"]
    search_fields = ["kb", "title", "description", "asset__name"]

    def get_queryset(self):
        qs = super().get_queryset()
        params = self.request.query_params
        asset = str(params.get("asset") or "").strip()
        # guard: a non-numeric asset value would raise ValueError -> 500
        if asset.isdigit():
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
        # (only for machines the user may see - same scope as the aggregates)
        try:
            for asset in _visible_assets_with_section(request):
                try:
                    ingest_if_stale(asset)
                except Exception:
                    logger.exception(
                        "winupdate dashboard ingest failed for asset %s", asset.id
                    )
        except Exception:
            logger.exception("winupdate dashboard ingestion sweep failed")

        # per-asset authorization: only aggregate what the user may see
        visible = visible_asset_ids_for(request)
        states_qs = WinupdState.objects.select_related("asset")
        items_qs = WinupdItem.objects
        if visible is not None:
            states_qs = states_qs.filter(asset_id__in=visible)
            items_qs = items_qs.filter(asset_id__in=visible)
        states = list(states_qs)
        status_counts = dict(
            items_qs.values_list("status")
            .annotate(n=Count("id"))
            .values_list("status", "n")
        )
        recent_failed = items_qs.filter(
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
        # same response for "does not exist" and "not yours": no existence
        # oracle for machines outside the user's asset scope
        if not asset or not _asset_is_visible(request, asset):
            return Response({"asset": ["not found"]}, 404)
        state = ingest_asset(asset)
        return Response(WinupdStateSerializer(state).data)
