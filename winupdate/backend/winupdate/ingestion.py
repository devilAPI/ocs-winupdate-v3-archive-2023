"""Ingestion of the agent's WinUpd template section into winupdate tables.

The Dart agent runs the template section 'WinUpd WIN' (PowerShell, JSON
output - see collector.ps1) and PUTs the rows as `template_inventory` data;
the server creates one asset.InventorySection row per update with one
InventoryField per template field. Machine-level state is repeated on every
row by the collector. This module turns those rows into WinupdState +
WinupdItem entries.
"""

import logging
from datetime import datetime

from asset.inventory_base.models import InventoryBase
from asset.inventory_section.models import InventorySection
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
                support_url=str(row.get("support_url", ""))[:1024],
                description=str(row.get("description", "")),
                source=str(row.get("source", ""))[:16],
            )
        )
    WinupdItem.objects.bulk_create(items)

    state.history_count = len(items)
    state.succeeded_count = sum(1 for i in items if i.status == "Succeeded")
    state.failed_count = sum(1 for i in items if i.status == "Failed")
    state.save()
    return state


def ingest_all_stale():
    """Sweep every asset having a WinUpd section (dashboard refresh)."""
    sections = list(Section.objects.filter(name=SECTION_NAME))
    if not sections:
        return 0
    asset_ids = InventorySection.objects.filter(
        template_section__in=sections
    ).values_list("base_id", flat=True)
    count = 0
    for asset in InventoryBase.objects.filter(id__in=asset_ids).distinct():
        try:
            ingest_asset(asset)
            count += 1
        except Exception:
            logger.exception("winupdate ingestion failed for asset %s", asset.id)
    return count
