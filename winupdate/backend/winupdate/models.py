"""Models for the winupdate extension.

The collector (see collector.ps1 / winupdate_setup.py) reports the machine's
Windows Update state as JSON rows through the v3 template-section system;
ingestion.py turns them into WinupdState + WinupdItem rows.
"""

from django.db import models

STATUS_SUCCEEDED = "Succeeded"


class WinupdState(models.Model):
    """Per-machine Windows Update state (last scan/install, service, reboot)."""

    asset = models.OneToOneField(
        "inventory_base.InventoryBase",
        on_delete=models.CASCADE,
        related_name="winupdate_state",
    )
    last_search = models.DateTimeField(null=True, blank=True)
    last_install = models.DateTimeField(null=True, blank=True)
    pending_reboot = models.BooleanField(default=False)
    service_state = models.CharField(max_length=64, blank=True, default="")
    history_count = models.IntegerField(default=0)
    succeeded_count = models.IntegerField(default=0)
    failed_count = models.IntegerField(default=0)
    last_scan = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-last_scan"]

    def __str__(self):
        return f"winupdate state of asset #{self.asset_id}"


class WinupdItem(models.Model):
    """One Windows Update history entry (or installed hotfix) per machine."""

    asset = models.ForeignKey(
        "inventory_base.InventoryBase",
        on_delete=models.CASCADE,
        related_name="winupdate_items",
    )
    kb = models.CharField(max_length=32, blank=True, default="")
    title = models.CharField(max_length=512, blank=True, default="")
    # ISO 8601 local datetime string ('yyyy-mm-ddThh:mm:ss') as emitted by
    # the collector (ToString('s')); stored as-is so '-date' ordering works.
    # If a future collector emits another format, parse it here or ordering
    # silently breaks.
    date = models.CharField(max_length=64, blank=True, default="")
    operation = models.CharField(max_length=32, blank=True, default="")
    status = models.CharField(max_length=32, blank=True, default="")
    result_code = models.CharField(max_length=8, blank=True, default="")
    support_url = models.CharField(max_length=1024, blank=True, default="")
    description = models.TextField(blank=True, default="")
    source = models.CharField(max_length=16, blank=True, default="")
    first_seen = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "kb"]
        indexes = [
            models.Index(fields=["asset", "status"]),
            models.Index(fields=["kb"]),
        ]

    def __str__(self):
        return f"{self.kb or self.title}@{self.asset_id}"
