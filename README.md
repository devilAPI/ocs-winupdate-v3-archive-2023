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

## Install (clean server)

The backend ships with its migrations (`backend/winupdate/migrations/`), so a
normal install applies them automatically. If you modified the models,
generate migrations **on the server** (it has the DB environment) and commit
them with the code as one atomic step:

```bash
# 0. (only after model changes) regenerate migrations ON THE SERVER:
#    python manage.py makemigrations winupdate
#    then copy extensions/winupdate/migrations/ back into your checkout

# 1. copy the extension into the server's extensions dir
#    (backend app content only: the folder that contains extension.json)
cp -r winupdate/backend/winupdate /opt/ocs-backend/extensions/winupdate

# 2. register, migrate, enable
cd /opt/ocs-backend
python manage.py extensions install winupdate
python manage.py extensions enable winupdate
python manage.py winupdate_setup     # creates the WinUpd WIN template section

# 3. restart the app server so the new routes are mounted
#    (runserver: kill + start; production: restart your WSGI workers)

# 4. frontend: copy into the console's public extensions dir
cp -r winupdate/frontend/winupdate <frontend>/public/extensions/winupdate
```

The section is attached to every `WIN` template; agents pick it up on their
next inventory run and report automatically. No client-side staging, no
deployment package, no scheduled task required.

## Production notes

- Ingestion is lazy and staleness-gated: a machine is re-ingested only when
  its inventory changed (`asset.last_update` vs the last ingest), and each
  ingest runs in a single DB transaction (snapshot replace is atomic).
- Frontend tables follow the API pagination (up to 40 pages x 500 rows).
- All endpoints are read-only except `ingest/` (admin/debug) and gated by the
  extension's own Django model permissions (`winupdate_view_winupdstate`).
- `winupdate_setup` is idempotent: safe to re-run after every upgrade
  (it refreshes the embedded collector).
- Security: all endpoints enforce the core per-asset authorization
  (`AssetScopeMixin` / `visible_asset_ids_for`): a permission-scoped user
  only ever sees machines they may already see in the console. Agent-supplied
  support URLs are reduced to http(s) schemes at ingestion (stored-XSS
  hardening), and the frontend additionally refuses to bind a non-http(s)
  URL to an href. Operations note: the `WinUpd WIN` template section runs
  PowerShell on every Windows agent at inventory time - this is the core
  template system working as designed, but it means anyone who can edit
  template sections has fleet code execution. Restrict template-edit
  permissions accordingly.

## Development

- Backend tests: `pytest extensions/winupdate` (inside the server venv)
- Data flow tests live in `backend/winupdate/tests/`
- Namespace: everything is namespaced `winupdate` / `WinUpd` (tables,
  API route, template section, frontend folder) — never touches core tables
  except reading inventory sections.

## License

GPLv2 (see [LICENSE](LICENSE)), like the original v2 plugin.
