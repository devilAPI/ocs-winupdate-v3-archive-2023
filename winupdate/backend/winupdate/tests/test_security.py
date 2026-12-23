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


# ---- round 2 fixes --------------------------------------------------------


@pytest.fixture
def scoped_user_with_add(assets, db):
    """Scoped user holding view + add permissions on the extension."""
    from asset.asset_group.models import AssetGroup
    from asset.inventory_base.models import InventoryBase
    from django.contrib.auth.models import Permission
    from group.models import GroupAssetScope

    user = User.objects.create_user("scopedadder", password="pw")
    group = Group.objects.create(name="winupd-scope-add-test")
    user.groups.add(group)
    visible_group = AssetGroup.objects.create(
        name="winupd-visible-add", user=user
    )
    visible_group.assets.set([InventoryBase.objects.get(id=assets[0].id)])
    GroupAssetScope.objects.create(group=group).asset_groups.set(
        [visible_group]
    )
    for codename in (
        "view_winupdstate",
        "view_winupditem",
        "add_winupdstate",
        "add_winupditem",
    ):
        user.user_permissions.add(Permission.objects.get(codename=codename))
    return user


def test_ingest_endpoint_is_asset_scoped(ingested, assets, scoped_user_with_add):
    """A scoped user cannot force-ingest (or read state of) a hidden machine;
    the 404 is identical to a nonexistent machine - no existence oracle."""
    from extensions.winupdate.views import WinupdIngestView

    factory = APIRequestFactory()

    def _post(user, asset_id):
        request = factory.post("/winupdate/ingest/", {"asset": asset_id})
        pytest.importorskip("rest_framework.test").force_authenticate(
            request, user=user
        )
        return WinupdIngestView.as_view()(request)

    # hidden machine -> 404, same shape as a nonexistent one
    r_hidden = _post(scoped_user_with_add, assets[1].id)
    r_missing = _post(scoped_user_with_add, 999999)
    assert r_hidden.status_code == 404
    assert r_missing.status_code == 404
    assert r_hidden.data == r_missing.data
    # visible machine -> allowed
    r_ok = _post(scoped_user_with_add, assets[0].id)
    assert r_ok.status_code == 200
    assert r_ok.data["asset"] == assets[0].id


def test_lazy_sweep_is_scoped(ingested, assets, scoped_user_with_add):
    """The machines-list lazy ingestion sweep only touches visible assets."""
    from extensions.winupdate import views as wv

    called = []

    def spy(asset):
        called.append(asset.id)

    original = wv.ingest_if_stale
    wv.ingest_if_stale = spy
    try:
        request = APIRequestFactory().get("/winupdate/machines/")
        pytest.importorskip("rest_framework.test").force_authenticate(
            request, user=scoped_user_with_add
        )
        view = wv.WinupdStateViewSet.as_view({"get": "list"})
        response = view(request)
        assert response.status_code == 200
        # only the visible machine is ever ingested
        assert set(called) <= {assets[0].id}
    finally:
        wv.ingest_if_stale = original


def _load_migration_0002():
    # loads the migration module by file path because Python module names
    # cannot start with a digit (import extensions.winupdate.migrations.0002...
    # is a SyntaxError). If 0002 is ever renamed, update this path.
    import importlib.util
    from pathlib import Path

    path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "0002_strip_non_http_support_urls.py"
    )
    spec = importlib.util.spec_from_file_location("winupdate_m0002", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_strips_stored_non_http_urls(db):
    """0002 blankens pre-upgrade javascript:/data: URLs even if the machine
    never reports again; http(s) URLs survive."""
    from django.apps import apps as global_apps

    from asset.inventory_base.models import InventoryBase
    from extensions.winupdate.models import WinupdItem

    asset = InventoryBase.objects.create(name="OLD-001", uuid="uuid-old-001")
    WinupdItem.objects.create(
        asset=asset, kb="KB0000009", support_url="javascript:alert(1)"
    )
    WinupdItem.objects.create(
        asset=asset, kb="KB0000010", support_url="https://good.example/x"
    )
    WinupdItem.objects.create(
        asset=asset, kb="KB0000011", support_url="data:text/html,x"
    )

    migration = _load_migration_0002()
    migration.strip_non_http_support_urls(global_apps, None)

    assert (
        WinupdItem.objects.get(asset=asset, kb="KB0000009").support_url == ""
    )
    assert (
        WinupdItem.objects.get(asset=asset, kb="KB0000010").support_url
        == "https://good.example/x"
    )
    assert (
        WinupdItem.objects.get(asset=asset, kb="KB0000011").support_url == ""
    )


def test_malformed_asset_param_is_not_a_500(ingested, assets, scoped_user_with_add):
    """?asset=<non-numeric> must not raise ValueError -> HTTP 500."""
    factory = APIRequestFactory()

    def _get(user, url):
        request = factory.get(url)
        pytest.importorskip("rest_framework.test").force_authenticate(
            request, user=user
        )
        from extensions.winupdate.views import (
            WinupdItemViewSet,
            WinupdStateViewSet,
        )

        if "/items/" in url:
            return WinupdItemViewSet.as_view({"get": "list"})(request)
        return WinupdStateViewSet.as_view({"get": "list"})(request)

    admin = User.objects.create_superuser("malformedadmin", "a@a.a", "pw")
    for url in ("/winupdate/items/?asset=abc", "/winupdate/machines/?asset=abc"):
        response = _get(admin, url)
        assert response.status_code == 200, url
    # numeric filter still works
    response = _get(admin, f"/winupdate/items/?asset={assets[0].id}")
    assert response.status_code == 200
