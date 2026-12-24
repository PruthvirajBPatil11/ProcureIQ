# H7 — Manager operations and release verification

## Release scope

A locally deployable decision-support pilot, **not commercially validated or authorized to transact**. Authenticated planner and viewer roles, five pages, one automatic manager workflow (History-based ML), three technical evaluation engines, H3 event sensitivity, H4 mock quote/pricing/timing, H5 combined inventory risk, H6/H6.1 historical reference. No changes to ledger schema, runtime dependencies, real supplier execution, manager balances, stored credentials or original datasets. The user reported H5 Docker healthy on port 8001 and H6 Windows 107 tests passing, then a dataset identity error. H6.1 fixes encoding/compression-only differences; exact local H6.1 completion was not reported. H7 includes it for convenience.

### Merge and run on Windows

1. Extract the patch and **merge**, not delete, its ProcureIQ-Clean contents into E:\ProcureIQ-Clean. Retain .env, Git files, virtualenv, data, model artifacts and named volumes.
2. Activate the existing environment. Run:
   ```powershell
   python -m pytest -q
   python scripts/verify_replay.py docs/evidence/h6_replay.json
   docker compose config --quiet
   docker compose up -d --build
   docker compose ps
   Invoke-RestMethod http://127.0.0.1:8001/ready
   ```
   Use the actual configured host port (8001 on the user's previous install, default 8000). Readiness must report ready and execution_authorized false. Do not use `docker compose down -v` in your data-bearing project.
3. Visit http://127.0.0.1:8001. Use the existing planner credentials. For first use, `docker compose exec api python -m procure_iq.cli credentials` prints the locally generated password; do not paste it into chat or commit it. For viewer access, the generated credentials file has a separate viewer password; inspect privately inside the state volume. Do not expose this HTTP Basic pilot to the Internet.
4. If H6 replay hasn't completed locally, `python scripts/replay_procurement.py` and then `python scripts/verify_replay.py data/replay/h6-report.json`. It uses the H1 archive and H2 model installed locally; portable verification permits only equivalent source content. The Performance page displays the shipped **reference**, not a claim that the local replay ran.

### Demo guide (5–7 minutes)

- Home: initialize only a fresh simulated ledger, review available INR, open inventory, calendar and fresh provider status.
- Buying: select weekly/monthly/quarterly/yearly, a city/all, budget and risk preference. Exact dates can focus demand. In the manager UI every request uses History-based ML, mock supplier quotes with timing and selling-price optimization, and bounded event sensitivity. No qualifying fresh match means no uplift; a no-event risk/economic gate remains required. The prior engines and explicit mode settings remain available to technical evaluation via the API, not the Buying form.
- Inspect demand quantiles, supplier cost/availability (mock), planned quantities, ideal price, price ceiling, no-event risk, existing holdings, and reason. No-buy is valid. A plan reserves nothing. Confirm only if reviewing the hypothetical purchase; expired quote or changed inventory requires regenerating.
- Inventory & Pricing: record a simulated sale and fees or update an asking price; expire remaining units after travel date. No real sale/payment occurs.
- Audit Log: approval and inventory actions with actor, amounts, dates and immutable plan references. Performance: ledger realized net contribution distinct from expected scenario contribution; closed-cohort feedback. Expand the Historical synthetic validation section for H6 evidence; all horizons independent.
- Restart the API; log in and verify purchases/balance persisted.

## Operations

Public loopback probes: GET /health (process), GET /ready (ledger, buying policy, market snapshot, calendar and hotel catalog). Ready means the core simulator is usable; optional models or provider feed may be unavailable separately. Protected GET /api/v2/operations reports verified core components, supported forecast engines and number of fresh provider scopes (no credentials, no provider polling). GET /metrics is planner-only: process-lifetime Prometheus text request count, duration sum/count by bounded route, status class. It resets on restart, does not implement a full monitoring stack. Request IDs, security headers, 4096-byte JSON body and same-origin POST rules remain. Local planner requests are unlimited by default (PROCURE_IQ_PLAN_LIMIT=0). A positive limit (1–1000 requests per 60 seconds per process) may be set in .env and applied by recreating the API container. Authentication-failure throttling and concurrency safeguards remain enabled. Do not expose this local configuration to untrusted networks. Single local API process, no external authentication/SaaS billing.

Container setup: loopback host binding, nonroot user, read-only image, isolated writable ledger and event volumes, no added Linux capabilities, memory/PID limits and bounded JSON-file logs (10 MB × 3 per container). Event worker runs only within its limited provider coverage; a running container does not prove fresh events. No token: calendar works, provider unavailable. Review `docker compose logs --tail 50 event-worker` privately. Metric scrape and alerting outside pilot are not installed.

### Snapshot and recovery

The ledger online backup uses the SQLite backup API (committed WAL state), checks integrity, foreign keys, required schema/triggers and independently reconciles the copied journal; no credentials/provider cache are included. It publishes only a verified standalone file, atomically without overwriting an existing one. It needs a filesystem supporting same-volume hard links (NTFS and normal Linux volumes); failure is safe. Copy backup out of the named volume:

```powershell
docker compose exec api python -m procure_iq.cli backup-ledger /state/backups/ledger-h7-01.sqlite3
New-Item -ItemType Directory -Force data/backups
docker compose cp api:/state/backups/ledger-h7-01.sqlite3 ./data/backups/ledger-h7-01.sqlite3
python -m procure_iq.cli verify-backup ./data/backups/ledger-h7-01.sqlite3
```

Each backup destination must be new. Compare SHA-256 to the returned backup receipt using Get-FileHash. Protect the exported file; it contains ledger activity. Keep it off the host/volume separately as appropriate. No automatic scheduler or offsite backup is included. Credentials are persisted separately; recovering on a new machine generates new access credentials. Provider cache can be re-fetched (not commercial settlement evidence).

Restore drill only into separate new/empty state, never overwrite the current populated ledger. For example, using an activated local environment in PowerShell:

```powershell
$oldState = $env:PROCURE_IQ_STATE_DIR
$env:PROCURE_IQ_STATE_DIR = (Join-Path (Get-Location) "data/restore-drill-h7")
python -m procure_iq.cli import-ledger ./data/backups/ledger-h7-01.sqlite3
python -m procure_iq.cli verify
$env:PROCURE_IQ_STATE_DIR = $oldState
```

Use a new drill directory each time. Import is offline and must never run against an active server state. The API must be stopped for any import into its destination; nonempty destination is refused. Do not delete original volumes to test restore. An authorized operator must plan any real recovery/volume cutover separately.

## Verification matrix

Source tests cover API roles, invalid inputs and cross-origin requests, journal/approval invariants, missing/corrupt models, quote expiry, tampering, calendar/provider failures, multiple forecast engines, all 12 engine/horizon combinations with mock supplier review, no-buy behavior, whole-portfolio risk and replay equivalence. The loopback Uvicorn smoke runs with isolated temporary state and no provider credentials; purchases, price review, sale settlement, backup, restart and verification are actually exercised. CI config adds Linux source checks, Windows regression, isolated Docker build/start/readiness/restart and cleanup. CI itself is not run by local edits; push and inspect Actions. The Docker daemon is not available in the build workspace, so H7 container runtime/visual browser acceptance remains a local action.

## Commercial release gates (not completed)

- Authorized TBO bookings, searches, supplier offers, availability, cancellations, settlement and true margin/fees; validate lineage, permissions, quality, point-in-time visibility.
- Independent prospective commercial validation, compare holdout baselines, quantify availability uplift, risk, uncertainty and real margin after inventory expiry. Do not tune using the same test period.
- Authorized supplier sandbox/production contract; idempotent order lifecycle, reconciliation, refunds/cancellations, payment/approval policies. Current mock adapter cannot execute.
- Tenant isolation, enterprise identity and RBAC, TLS termination and secret rotation, migrations/managed transactional storage, monitoring/alerting, backup RPO/RTO tests, load/security reviews, incident response and legal/commercial approval.
- Obtain manager feedback and improve calibration, date coverage, lead-specific policy and existing inventory revaluation. No claim of perfect demand estimates, full availability or guaranteed profits.
