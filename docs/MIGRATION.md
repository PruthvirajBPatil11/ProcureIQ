# Optional: keep your INR manager purchases

If you do not need previous simulated purchases, skip this page entirely. Keep the old folder backed up and start fresh.

This procedure transfers the V2 manager database only, not old USD historical generators, ranking artifacts, models, event databases or saved dashboards. The original source remains untouched. All rows and approved plan provenance are preserved. Previous unapproved plans are not visible in the simplified product and must be regenerated.

## Export a snapshot from the old project

From PowerShell in the original project, with the old API running and the V2 manager installed:

```powershell
cd E:\ProcureIQ
docker compose exec api python -c "import sqlite3; from pathlib import Path; p=Path('/app/dashboard-runs/manager-v2/ledger.sqlite3'); assert p.is_file(), 'No manager ledger'; s=sqlite3.connect(p); t=sqlite3.connect('/tmp/manager-export.sqlite3'); s.backup(t); t.close(); s.close()"
docker compose cp api:/tmp/manager-export.sqlite3 .\manager-export.sqlite3
docker compose down
```

If you launched using the V2 override, include `-f docker-compose.yml -f docker-compose.v2.yml` after `docker compose` in these commands. Do **not** use `down -v`. Keep your backup private. If the database path is absent, stop and retain the old state rather than making an empty fabricated import.

## Import into the clean project

Before initializing any budget in the new project, start it once with the README command, then stop its API. Copy the exported file into a `migration` folder inside the clean project.

```powershell
cd E:\ProcureIQ-Clean
New-Item -ItemType Directory -Force migration
Copy-Item E:\ProcureIQ\manager-export.sqlite3 .\migration\manager-export.sqlite3
docker compose up -d --build
docker compose stop api
$migration = (Resolve-Path .\migration).Path
docker compose run --rm --no-deps --volume "${migration}:/import:ro" api python -m procure_iq.cli import-ledger /import/manager-export.sqlite3
docker compose up -d
docker compose exec api python -m procure_iq.cli verify
```

The importer verifies SQLite integrity, journal replay, old plan-to-purchase links, and reconciliation in a temporary backup before atomically installing it. It refuses any destination with recorded transactions. If verification fails, no populated ledger is replaced. Re-open Home and compare your available budget and inventory counts with your exported workspace. Generated login credentials for the new service are separate.

**Offline import only:** do not run the import while the API is serving. Back up first. For an old local (non-Docker) V2 run, locate its `manager-v2/ledger.sqlite3`, stop the old server, produce a SQLite backup, and use the same importer with the actual backup path. Never copy a running SQLite main file without the SQLite backup operation.

Keep the old repository and backups until you have confirmed the new workspace. Only then decide whether to archive the old repo; no Git history rewrite or remote push is performed by this release.
