"""DRF serializers for the winupdate extension."""

from rest_framework import serializers

from .models import WinupdItem, WinupdState


class WinupdStateSerializer(serializers.ModelSerializer):
    asset_name = serializers.CharField(source="asset.name", read_only=True)

    class Meta:
        model = WinupdState
        fields = [
            "id",
            "asset",
            "asset_name",
            "last_search",
            "last_install",
            "pending_reboot",
            "service_state",
            "history_count",
            "succeeded_count",
            "failed_count",
            "last_scan",
            "last_error",
        ]


class WinupdItemSerializer(serializers.ModelSerializer):
    asset_name = serializers.CharField(source="asset.name", read_only=True)

    class Meta:
        model = WinupdItem
        fields = [
            "id",
            "asset",
            "asset_name",
            "kb",
            "title",
            "date",
            "operation",
            "status",
            "result_code",
            "support_url",
            "description",
            "source",
            "first_seen",
            "last_seen",
        ]
