"""One-time setup: create the WinUpd WIN template section.

The collector (collector.ps1) is embedded verbatim into the section target:
the agent executes template sections with powershell.exe -Command, and the
target column is a TextField, so no client-side staging or bootstrap
deployment package is needed (unlike file-based collectors). The collector
file must not contain any double-quote character - winupdate_setup refuses
to install one that does.
"""

import logging
from pathlib import Path

from django.core.management.base import BaseCommand
from inventory.field.models import Field
from inventory.section.models import Section
from inventory.template.models import Template

logger = logging.getLogger("extensions.winupdate")

SECTION_NAME = "WinUpd WIN"
OS_KEYS = ["WIN"]

COLLECTOR_PATH = Path(__file__).resolve().parents[2] / "collector.ps1"

# template field name -> (json row key, order)
FIELD_SPECS = [
    ("KB", "KB", 1),
    ("TITLE", "TITLE", 2),
    ("DATE", "DATE", 3),
    ("OPERATION", "OPERATION", 4),
    ("STATUS", "STATUS", 5),
    ("RESULT_CODE", "RESULT_CODE", 6),
    ("SUPPORT_URL", "SUPPORT_URL", 7),
    ("DESCRIPTION", "DESCRIPTION", 8),
    ("SOURCE", "SOURCE", 9),
    ("LAST_SEARCH", "LAST_SEARCH", 10),
    ("LAST_INSTALL", "LAST_INSTALL", 11),
    ("PENDING_REBOOT", "PENDING_REBOOT", 12),
    ("SERVICE_STATE", "SERVICE_STATE", 13),
    ("ERROR", "ERROR", 14),
]


def collector_target():
    """The PowerShell collector as an inline template-section target."""
    source = COLLECTOR_PATH.read_text(encoding="utf-8")
    if '"' in source:
        raise ValueError(
            "collector.ps1 must not contain double quotes: it is passed as "
            "a powershell.exe -Command argument"
        )
    # normalize newlines: the target travels through JSON payloads
    return " ".join(line.strip() for line in source.splitlines() if line.strip())


class Command(BaseCommand):
    help = (
        "Provision the winupdate extension: WinUpd WIN template section "
        "with the inline PowerShell collector."
    )

    def handle(self, *args, **options):
        target = collector_target()
        templates = list(Template.objects.filter(os__in=OS_KEYS))
        if not templates:
            self.stdout.write(
                self.style.WARNING(
                    f"no template with os in {OS_KEYS} found - skip section "
                    f"'{SECTION_NAME}'. Install the core default templates first."
                )
            )
            return
        for template in templates:
            # heal sections of this name attached outside the WIN family
            for stale in Section.objects.filter(name=SECTION_NAME).exclude(
                template__os__in=OS_KEYS
            ):
                self.stdout.write(
                    f"removing misplaced section '{stale.name}' from template "
                    f"'{stale.template.name}' (os={stale.template.os})"
                )
                stale.delete()
            section = Section.objects.filter(
                name=SECTION_NAME, template=template
            ).first()
            created = section is None
            if section is None:
                section = Section.objects.create(
                    name=SECTION_NAME,
                    template=template,
                    retrieval_method="PW",
                    retrieval_output="JSON",
                    target=target,
                    is_active=True,
                )
            else:
                section.retrieval_method = "PW"
                section.retrieval_output = "JSON"
                section.target = target
                section.template = template
                section.is_active = True
                section.save()
            self.stdout.write(
                f"{'created' if created else 'updated'} template section "
                f"'{SECTION_NAME}' on '{template.name}' (os={template.os})"
            )
            self._ensure_fields(section)
        self.stdout.write(self.style.SUCCESS("winupdate setup done."))

    def _ensure_fields(self, section):
        for name, retrieval_value, order in FIELD_SPECS:
            _, created = Field.objects.update_or_create(
                section=section,
                name=name,
                defaults={
                    "retrieval_value": retrieval_value,
                    "retrieval_method": None,
                    "retrieval_output": None,
                    "order": order,
                },
            )
            self.stdout.write(
                f"{'created' if created else 'updated'} section field '{name}'"
            )
        valid_names = {name for name, _, _ in FIELD_SPECS}
        for stale in Field.objects.filter(section=section).exclude(
            name__in=valid_names
        ):
            stale.delete()
            self.stdout.write(f"removed stale section field '{stale.name}'")
