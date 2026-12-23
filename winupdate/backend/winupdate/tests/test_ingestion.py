"""Tests for the winupdate extension backend.

Run inside the OCS v3 backend test environment (pytest):
copy the extension into EXTENSIONS_DIR, install+enable it, then:
    pytest extensions/winupdate
"""

import pytest

from extensions.winupdate.ingestion import _as_bool, _as_dt, ingest_asset
from extensions.winupdate.models import WinupdItem, WinupdState


@pytest.fixture
def asset(db):
    from asset.inventory_base.models import InventoryBase

    return InventoryBase.objects.create(name="WIN-001", uuid="uuid-win-001")


# row list format produced by the collector / template section
def _row(**overrides):
    row = {
        "kb": "KB5031354",
        "title": "2023-10 Cumulative Update for Windows 11",
        "date": "2023-10-12T18:04:12",
        "operation": "Installation",
        "status": "Succeeded",
        "result_code": "2",
        "support_url": "https://support.microsoft.com/",
        "description": "Cumulative update",
        "source": "history",
        "last_search": "2023-12-23T10:00:00",
        "last_install": "2023-10-12T18:05:00",
        "pending_reboot": "False",
        "service_state": "Running",
        "error": "",
    }
    row.update(overrides)
    return row


def test_as_bool():
    assert _as_bool("True") is True
    assert _as_bool("true") is True
    assert _as_bool("1") is True
    assert _as_bool("False") is False
    assert _as_bool("") is False


def test_as_dt_parses_and_rejects():
    assert _as_dt("2023-12-23T10:00:00") is not None
    assert _as_dt("") is None
    assert _as_dt("not a date") is None


def test_ingest_creates_state_and_items(asset):
    state = ingest_asset(asset, rows=[_row(), _row(kb="KB5005463", status="Failed", result_code="4", source="hotfix")])

    assert state.history_count == 2
    assert state.succeeded_count == 1
    assert state.failed_count == 1
    assert state.pending_reboot is False
    assert state.service_state == "Running"
    assert state.last_search is not None
    assert state.last_install is not None
    assert state.last_scan is not None
    assert WinupdItem.objects.filter(asset=asset).count() == 2
    item = WinupdItem.objects.get(asset=asset, kb="KB5031354")
    assert item.operation == "Installation"
    assert item.support_url == "https://support.microsoft.com/"


def test_ingest_is_snapshot_replace(asset):
    ingest_asset(asset, rows=[_row()])
    ingest_asset(asset, rows=[_row(kb="KB9999999", status="Failed", result_code="4")])
    items = WinupdItem.objects.filter(asset=asset)
    assert items.count() == 1
    assert items.first().kb == "KB9999999"


def test_ingest_empty_rows_sets_error(asset):
    state = ingest_asset(asset, rows=[])
    assert state.last_error
    assert WinupdItem.objects.filter(asset=asset).count() == 0


def test_ingest_missing_dates(asset):
    state = ingest_asset(
        asset,
        rows=[_row(last_search="", last_install="", pending_reboot="True")],
    )
    assert state.last_search is None
    assert state.last_install is None
    assert state.pending_reboot is True


def test_state_one_per_asset(asset):
    ingest_asset(asset, rows=[_row()])
    ingest_asset(asset, rows=[_row()])
    assert WinupdState.objects.filter(asset=asset).count() == 1


def test_is_stale_logic(asset):
    from extensions.winupdate.ingestion import is_stale

    # no state -> stale
    assert is_stale(None, asset) is True
    state = ingest_asset(asset, rows=[_row()])
    # no last_update on the asset yet, but we have ingested -> not stale
    assert is_stale(state, asset) is False
    from datetime import timedelta

    from asset.inventory_base.models import InventoryBase
    from django.utils import timezone

    # last_update is auto-updated on save (auto_now): use queryset.update()
    # to pin it to a fixed value like a real inventory contact would
    InventoryBase.objects.filter(id=asset.id).update(
        last_update=timezone.now() + timedelta(minutes=5)
    )
    asset.refresh_from_db()
    assert is_stale(state, asset) is True
    # last_update older than last_scan -> not stale
    InventoryBase.objects.filter(id=asset.id).update(
        last_update=timezone.now() - timedelta(days=365)
    )
    asset.refresh_from_db()
    state.refresh_from_db()
    assert is_stale(state, asset) is False


def test_ingest_if_stale_is_cheap_noop(asset):
    from extensions.winupdate.ingestion import ingest_if_stale

    ingest_asset(asset, rows=[_row()])
    item_ids = list(
        WinupdItem.objects.filter(asset=asset).values_list("id", flat=True)
    )
    ingest_if_stale(asset)  # not stale -> no re-ingest
    assert sorted(
        WinupdItem.objects.filter(asset=asset).values_list("id", flat=True)
    ) == sorted(item_ids)


def test_ingest_is_atomic_on_error(asset, monkeypatch):
    # a failing bulk_create must not leave the table half-replaced
    ingest_asset(asset, rows=[_row()])

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(WinupdItem.objects, "bulk_create", boom)
    try:
        ingest_asset(asset, rows=[_row(kb="KB0000001")])
    except Exception:
        pass
    # the previous snapshot survived
    assert WinupdItem.objects.filter(asset=asset).count() == 1
    assert WinupdItem.objects.get(asset=asset).kb == "KB5031354"


def test_empty_rows_stamp_last_scan(asset):
    """Empty reports must stamp last_scan, else is_stale() stays True forever
    and the lazy sweep re-reads the asset on every request."""
    from extensions.winupdate.ingestion import ingest_if_stale, is_stale

    state = ingest_asset(asset, rows=[])
    assert state.last_scan is not None
    assert is_stale(state, asset) is False
    # a second call is a cheap no-op, not a re-read
    ingest_if_stale(asset)
    assert WinupdState.objects.filter(asset=asset).count() == 1
