# WinUpdate — Windows Update extension for OCS Inventory NG 3.x

Rewrite of the classic v2 `winupdate` plugin (Perl/PHP era, see `v2-plugin/`)
as a native **OCS Inventory v3 extension**: Django + DRF backend, Vue 3
frontend module, Dart-agent integration via the v3 template-section system.
No PHP, no Perl, no v2 plugin mechanisms.

## What it does

- **Inventory**: every Windows machine reports its Windows Update state
  through a v3 template section (`WinUpd WIN`, PowerShell, JSON output):
  - update history entries (KB, title, date, operation, result status and
    raw result code, support URL, description)
  - installed hotfixes that never appear in the update history
  - machine-level state: last successful scan, last successful install,
    pending-reboot flag, Windows Update service state
- **Backend**: `/api/winupdate/` — `dashboard/`, `machines/`, `items/`,
  `ingest/` (DRF, model-permission gated)
- **Frontend**: "Windows Update" console menu (dashboard with status pie and
  recent failures, machines table, update-history table with KB/status
  filters) plus a widget on each machine's detail page. i18n: en/fr/de.

## Architecture (why no staging/bootstrap package)

The collector (`backend/winupdate/collector.ps1`) is embedded into the
template section's `target` (a `TextField`) by the `winupdate_setup`
management command, as a base64 payload decoded and `Invoke-Expression`-ed
by the agent's `powershell.exe -Command` invocation. So — unlike file-based
collectors — nothing has to be staged on the client first and no bootstrap
deployment package is needed. Base64-embedding also sidesteps all
command-line quoting and statement-separator pitfalls.

```
agent (Dart)                     server (Django)
┌────────────────────┐  PUT template_inventory   ┌─────────────────────────┐
│ runs section        │ ────────────────────────▶ │ asset.InventorySection  │
│ 'WinUpd WIN' (PW/   │                           │  (per-update rows)      │
│ JSON) → collector   │                           │        │ ingestion.py   │
│ .ps1 (inline)       │                           │        ▼                │
└────────────────────┘                           │ WinupdState/WinupdItem  │
                                                 │  (own extension tables) │
                                                 └───────────┬─────────────┘
                                                   /api/winupdate/* ◀── Vue
```

## Install

```bash
# 1. copy the extension folder into the server's extensions dir
cp -r winupdate /opt/ocs-backend/extensions/winupdate
cd /opt/ocs-backend
python manage.py extensions install winupdate
python manage.py extensions enable winupdate
python manage.py winupdate_setup     # creates the WinUpd WIN template section

# 2. frontend: copy into the console's public extensions dir
cp -r winupdate/frontend/winupdate <frontend>/public/extensions/winupdate
```

The section is attached to every `WIN` template; agents pick it up on their
next inventory run and report automatically.

## Development

- Backend tests: `pytest extensions/winupdate` (inside the server venv)
- Data flow tests live in `backend/winupdate/tests/`
- Namespace: everything is namespaced `winupdate` / `WinUpd` (tables,
  API route, template section, frontend folder) — never touches core tables
  except reading inventory sections.

## License

GPLv2, like the original v2 plugin (`v2-plugin/LICENSE`).
