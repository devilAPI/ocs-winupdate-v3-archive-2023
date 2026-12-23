"""Ingestion of the agent's WinUpd template section into winupdate tables.

The Dart agent runs the template section 'WinUpd WIN' (PowerShell, JSON
output - see collector.ps1) and PUTs the rows as `template_inventory` data;
the server creates one asset.InventorySection row per update with one
InventoryField per template field. Machine-level state is repeated on every
row by the collector. This module turns those rows into WinupdState +
WinupdItem entries.

Ingestion is lazy and cheap: an asset is only re-ingested when its inventory
data is newer than the last ingestion (`asset.last_update` vs
`state.last_scan`), so dashboard/machine requests do not trigger a full
fleet re-sweep on every call. The manual `ingest/` endpoint forces a re-run.
"""

import logging
from datetime import datetime

from asset.inventory_base.models import InventoryBase
from asset.inventory_section.models import InventorySection
from django.db import transaction
from django.utils import timezone
from inventory.section.models import Section

from .models import WinupdItem, WinupdState

logger = logging.getLogger("extensions.winupdate")

SECTION_NAME = "WinUpd WIN"

# template field name -> payload key (identical here; kept explicit for clarity)
FIELD_KEYS = {
    "KB": "kb",
    "TITLE": "title",
    "DATE": "date",
    "OPERATION": "operation",
    "STATUS": "status",
    "RESULT_CODE": "result_code",
    "SUPPORT_URL": "support_url",
    "DESCRIPTION": "description",
    "SOURCE": "source",
    "LAST_SEARCH": "last_search",
    "LAST_INSTALL": "last_install",
    "PENDING_REBOOT": "pending_reboot",
    "SERVICE_STATE": "service_state",
    "ERROR": "error",
}


def _as_bool(value):
    return str(value).strip().lower() in ("true", "1", "yes")


def _clean_url(value):
    """Only http(s) URLs survive: agent-supplied URLs end up as clickable
    hrefs in the console, so a javascript: URI would be stored XSS."""
    url = str(value or "").strip()
    if url.startswith("https://") or url.startswith("http://"):
        return url
    return ""


def _as_dt(value):
    """Parse the collector's ISO-ish datetime strings; None when invalid."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return dt


def get_section_rows(asset):
    """Return the stored WinUpd rows for an asset as a list of dicts."""
    rows = []
    sections = InventorySection.objects.filter(
        base=asset, template_section__name=SECTION_NAME
    ).prefetch_related("fields__template_field")
    for section in sections:
        row = {}
        for field in section.fields.all():
            key = field.template_field.name if field.template_field else None
            if key in FIELD_KEYS:
                row[FIELD_KEYS[key]] = field.value or ""
        if row:
            rows.append(row)
    return rows


def is_stale(state, asset):
    """True when the asset's inventory changed since the last ingestion.

    Unknown freshness (no state row / no last_update) counts as stale so
    the first report after installation is always ingested.
    """
    if state is None:
        return True
    last_update = getattr(asset, "last_update", None)
    if not last_update:
        # cannot tell: only re-ingest when we never have
        return state.last_scan is None
    if state.last_scan is None:
        return True
    return last_update > state.last_scan


@transaction.atomic
def ingest_asset(asset, rows=None):
    """Replace the WinupdState + WinupdItem snapshot for one asset.

    `rows` is the list of row dicts from the template section; when None it
    is read from the stored InventorySection rows.
    """
    if rows is None:
        rows = get_section_rows(asset)

    state, _ = WinupdState.objects.get_or_create(asset=asset)

    if not rows:
        state.last_error = "no windows update section data reported"
        state.save()
        return state

    first = rows[0]
    state.last_search = _as_dt(first.get("last_search"))
    state.last_install = _as_dt(first.get("last_install"))
    state.pending_reboot = _as_bool(first.get("pending_reboot"))
    state.service_state = str(first.get("service_state", ""))[:64]
    state.last_error = str(first.get("error", ""))[:2000]
    state.last_scan = timezone.now()

    # snapshot replace: the update history is idempotent to re-read, and
    # entries that disappear from history must not linger forever
    WinupdItem.objects.filter(asset=asset).delete()
    items = []
    for row in rows:
        items.append(
            WinupdItem(
                asset=asset,
                kb=str(row.get("kb", ""))[:32],
                title=str(row.get("title", ""))[:512],
                date=str(row.get("date", ""))[:64],
                operation=str(row.get("operation", ""))[:32],
                status=str(row.get("status", ""))[:32],
                result_code=str(row.get("result_code", ""))[:8],
                support_url=_clean_url(row.get("support_url", ""))[:1024],
                description=str(row.get("description", ""))[:10000],
                source=str(row.get("source", ""))[:16],
            )
        )
    WinupdItem.objects.bulk_create(items)

    state.history_count = len(items)
    state.succeeded_count = sum(1 for i in items if i.status == "Succeeded")
    state.failed_count = sum(1 for i in items if i.status == "Failed")
    state.save()
    return state


def ingest_if_stale(asset):
    """Ingest one asset only when its inventory data changed. Cheap no-op
    otherwise; used by the lazy dashboard/machine endpoints."""
    state = WinupdState.objects.filter(asset=asset).first()
    if not is_stale(state, asset):
        return state
    return ingest_asset(asset)


def assets_with_section():
    """All assets that reported a WinUpd section at least once."""
    sections = list(Section.objects.filter(name=SECTION_NAME))
    if not sections:
        return InventoryBase.objects.none()
    return InventoryBase.objects.filter(
        id__in=InventorySection.objects.filter(
            template_section__in=sections
        ).values_list("base_id", flat=True)
    ).distinct()


def ingest_all_stale():
    """Sweep only the assets whose inventory changed since last ingest."""
    count = 0
    for asset in assets_with_section():
        try:
            before = WinupdState.objects.filter(asset=asset).values_list(
                "last_scan", flat=True
            ).first()
            state = ingest_if_stale(asset)
            if state and (before is None or state.last_scan != before):
                count += 1
        except Exception:
            logger.exception("winupdate ingestion failed for asset %s", asset.id)
    return count
