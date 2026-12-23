"""Tests for the winupdate_setup management command."""

import pytest
from django.core.management import call_command

from inventory.section.models import Section
from inventory.template.models import Template

from extensions.winupdate.management.commands.winupdate_setup import (
    FIELD_SPECS,
    SECTION_NAME,
    collector_target,
)


@pytest.fixture
def win_template(db):
    return Template.objects.create(name="Windows", os="WIN")


@pytest.fixture
def deb_template(db):
    return Template.objects.create(name="Debian", os="DEB")


def test_collector_target_has_no_double_quotes():
    target = collector_target()
    assert '"' not in target
    assert "Microsoft.Update.Session" in target


def test_collector_target_refuses_double_quotes(tmp_path, monkeypatch):
    import extensions.winupdate.management.commands.winupdate_setup as mod

    bad = tmp_path / "collector.ps1"
    bad.write_text('Write-Output "oops"', encoding="utf-8")
    monkeypatch.setattr(mod, "COLLECTOR_PATH", bad)
    with pytest.raises(ValueError):
        collector_target()


def test_setup_creates_section_and_fields(win_template, deb_template):
    call_command("winupdate_setup")

    # setup attaches the section to EVERY WIN template (core templates
    # included): assert per-template uniqueness instead of a global count
    for tpl in Template.objects.filter(os="WIN"):
        assert (
            Section.objects.filter(name=SECTION_NAME, template=tpl).count() == 1
        )
    section = Section.objects.get(name=SECTION_NAME, template=win_template)
    assert section.retrieval_method == "PW"
    assert section.retrieval_output == "JSON"
    assert section.is_active is True
    assert "Microsoft.Update.Session" in section.target
    assert not Section.objects.filter(name=SECTION_NAME, template=deb_template).exists()
    assert section.fields.count() == len(FIELD_SPECS)
    for name, key, order in FIELD_SPECS:
        field = section.fields.get(name=name)
        assert field.retrieval_value == key
        assert field.order == order


def test_setup_is_idempotent(win_template):
    call_command("winupdate_setup")
    call_command("winupdate_setup")
    assert (
        Section.objects.filter(name=SECTION_NAME, template=win_template).count() == 1
    )


def test_setup_updates_existing_target(win_template):
    call_command("winupdate_setup")
    section = Section.objects.get(name=SECTION_NAME, template=win_template)
    section.target = "old"
    section.save()
    call_command("winupdate_setup")
    section.refresh_from_db()
    assert "Microsoft.Update.Session" in section.target
