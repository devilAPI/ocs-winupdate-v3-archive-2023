"""Security regression tests: per-asset authorization (AssetScopeMixin),
URL scheme filtering, description cap."""

import pytest
from django.contrib.auth.models import Group, User
from rest_framework.test import APIRequestFactory

from extensions.winupdate.ingestion import ingest_asset
from extensions.winupdate.models import WinupdItem, WinupdState
from extensions.winupdate.views import WinupdItemViewSet


@pytest.fixture
def assets(db):
    from asset.inventory_base.models import InventoryBase

    a1 = InventoryBase.objects.create(name="IN-001", uuid="uuid-in-001")
    a2 = InventoryBase.objects.create(name="OUT-001", uuid="uuid-out-001")
    return [a1, a2]


@pytest.fixture
def ingested(assets):
    def _row(kb, url="https://support.microsoft.com/x", desc="d"):
        return {
            "kb": kb,
            "title": f"Update {kb}",
            "date": "2023-10-12T18:04:12",
            "operation": "Installation",
            "status": "Succeeded",
            "result_code": "2",
            "support_url": url,
            "description": desc,
            "source": "history",
            "last_search": "2023-12-23T10:00:00",
            "last_install": "2023-10-12T18:05:00",
            "pending_reboot": "False",
            "service_state": "Running",
            "error": "",
        }

    for asset in assets:
        ingest_asset(
            asset,
            rows=[
                _row("KB0000001"),
                _row("KB0000002", url="javascript:alert(1)"),
                _row("KB0000003", url="https://go.microsoft.com/fwlink/?LinkId=1"),
                _row("KB0000004", desc="x" * 20000),
            ],
        )
    return _row


# ---- ingestion hardening -------------------------------------------------


def test_non_http_support_urls_are_dropped(ingested, assets):
    item = WinupdItem.objects.get(asset=assets[0], kb="KB0000002")
    assert item.support_url == ""  # javascript: URI never reaches the console


def test_http_support_urls_survive(ingested, assets):
    item = WinupdItem.objects.get(asset=assets[0], kb="KB0000003")
    assert item.support_url.startswith("https://")


def test_description_is_capped(ingested, assets):
    item = WinupdItem.objects.get(asset=assets[0], kb="KB0000004")
    assert len(item.description) == 10000


# ---- per-asset authorization ---------------------------------------------


@pytest.fixture
def scoped_user(assets, db):
    """A non-superuser who may only see assets[0] (via group asset scope)."""
    from asset.asset_group.models import AssetGroup
    from asset.inventory_base.models import InventoryBase
    from group.models import GroupAssetScope

    user = User.objects.create_user("scopeduser", password="pw")
    group = Group.objects.create(name="winupd-scope-test")
    user.groups.add(group)
    visible_group = AssetGroup.objects.create(
        name="winupd-visible", user=user
    )
    visible_group.assets.set([InventoryBase.objects.get(id=assets[0].id)])
    GroupAssetScope.objects.create(group=group).asset_groups.set(
        [visible_group]
    )
    # the extension's view permissions, but NOT view_all_assets
    from django.contrib.auth.models import Permission

    for codename in ("view_winupdstate", "view_winupditem"):
        user.user_permissions.add(
            Permission.objects.get(codename=codename)
        )
    return user


def _list_items(user):
    request = APIRequestFactory().get("/winupdate/items/")
    force = pytest.importorskip("rest_framework.test").force_authenticate
    force(request, user=user)
    view = WinupdItemViewSet.as_view({"get": "list"})
    response = view(request)
    # paginated dict or plain list depending on test settings
    data = getattr(response, "data", None)
    results = data["results"] if isinstance(data, dict) else data
    return response, results


def test_scoped_user_sees_only_visible_machines(ingested, assets, scoped_user):
    response, results = _list_items(scoped_user)
    assert response.status_code == 200
    asset_ids = {r["asset"] for r in results}
    assert asset_ids == {assets[0].id}
    # every row belongs to the visible machine only
    assert all(r["asset_name"] == "IN-001" for r in results)


def test_scoped_user_cannot_filter_into_hidden_machines(ingested, assets, scoped_user):
    request = APIRequestFactory().get(f"/winupdate/items/?asset={assets[1].id}")
    force = pytest.importorskip("rest_framework.test").force_authenticate
    force(request, user=scoped_user)
    view = WinupdItemViewSet.as_view({"get": "list"})
    response = view(request)
    assert response.status_code == 200
    data = getattr(response, "data", None)
    results = data["results"] if isinstance(data, dict) else data
    assert results == []


def test_superuser_sees_all(ingested, assets, scoped_user):
    admin = User.objects.create_superuser("winupdadmin", "a@a.a", "pw")
    response, results = _list_items(admin)
    assert {r["asset"] for r in results} == {
        assets[0].id,
        assets[1].id,
    }
