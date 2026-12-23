"""Strip non-http(s) support URLs stored by pre-1.0.1 versions.

The ingest-time scheme filter (v1.0.1) only applies to newly reported data;
staleness-gated re-ingestion never revisits rows of machines that stop
reporting. This one-time data migration blankens any stored support URL that
is not an http(s) URL, closing the window for rows ingested before the fix.
"""

from django.db import migrations


def strip_non_http_support_urls(apps, schema_editor):
    WinupdItem = apps.get_model("winupdate", "WinupdItem")
    for item in (
        WinupdItem.objects.exclude(support_url="")
        .only("id", "support_url")
        .iterator(chunk_size=1000)
    ):
        url = (item.support_url or "").strip()
        if not url.startswith("http://") and not url.startswith("https://"):
            item.support_url = ""
            item.save(update_fields=["support_url"])


class Migration(migrations.Migration):
    dependencies = [
        ("winupdate", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(
            strip_non_http_support_urls, migrations.RunPython.noop
        ),
    ]
