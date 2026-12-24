# Clean product architecture

The manager uses a single same-origin frontend and FastAPI backend. No historical USD dashboard or legacy phase dependencies.

```
Home → Buying (window, event/city, INR budget, risk)
         ↓ verified scenario-based recommendation
      explicit confirmation
         ↓ atomic database transaction
     Inventory & Pricing → recorded sales / expiry
         ↓ append-only journal
     Audit Log + Performance & Insights
         ↓ previous matured results, conservative correction
      next Buying recommendation
```

## What is retained

- **Calendar and observed public travel context** — `datasets/india_market_calendar/v1/`: 15 markets, 721 market/event/edition calendar rows (2024–2028), 180 city-month rows, 571 airport-month observations, 7,912 directed-route-month observations and 2,376 comparable route-month seasonality rows. Dates can be published, fixed-date, holiday references, moon-dependent, tentative or broad recurring windows. They are not verified attendance/demand. The derivation source is DGCA-derived aviation data; source URLs, notes, retrieval dates and license attribution are in `sources.csv` and `upstream/`. See `manifest.json` for per-file integrity.
- **One event worker** — PredictHQ only. A 35 km search radius and 45-day forward window (up to 3 pages of 50 records per market), token optional. Every 6 hours across 15 markets, bounded retries and failure deferral on authentication/rate-limit errors. The normalized store verifies snapshot provenance, and status keeps unavailable/stale records separate from fresh records. Neither live events nor calendar dates independently quantify demand uplift.
- **One buying model** — two complete prior years (2024–25) of monthly daily-passenger seasonality, index 100 means comparable monthly average. Holdout proxy WAPE on Jan–Oct 2026: airports 7.30% versus flat 9.82%, routes 13.12% versus 14.22%. This is a passenger proxy comparison, not a real TBO demand forecast or causal validation. Wide horizons use one representative service date per included month; clicking a dated event restricts candidate generation to that exact review date. Recurring/broad dates are not invented. Candidate prices and inventory availability are synthetic, native INR.
- **One optimizer** — SciPy HiGHS mixed-integer solver with 5/10/20-unit options, 20 joint scenarios including demand, cancellation and net price, budget, diversification and CVaR. Conservative/balanced/aggressive limit modeled CVaR at 5/10/20% of the new planning budget. 90% CVaR is average of the two worst modeled nonnegative losses in this 20-scenario grid. It is not a hard cap on actual loss. Budget can remain unused. City, supplier and type caps 35%, 25%, 75%; at most 12 positions. These are transparent example policies, not TBO-approved settings. Each plan's amounts and constraints are independently rechecked in integer paise before approving, with date, input, data, version and ledger-revision verification.
- **One persistent state** — SQLite atomic writes, idempotent requests, append-only transaction history, versioned lot operations and plan receipts. Amounts are integer paise. Opening budget + realized contribution = available cash + outstanding acquisition cost. Recorded sales less fee and sold acquisition cost contribute to profit; expired units write off acquisition cost. Price changes alone do not affect cash. 
- **One feedback loop** — only closed, past-service optimized purchases within 365 days train a downside-only cohort correction. At least five comparable lots on three distinct service dates; shrink clipped actual/baseline ratios toward original assumptions using ten prior-equivalent lots, no material change under five percentage points. Floors 60% for volume and 70% for net price; these bound corrections, not real losses. Actual sold units are inventory-censored. A previous plan's immutable baseline prevents compounded corrections. New purchases rerun the same risk optimizer, no autonomous execution.
- **Plain language** — reason for a recommendation is presented using recorded market, scenario, date and risk values. No LLM server, additional API credential, prompt-generated amounts or AI authority. Technical diagnostics are not separate user-facing workflows.

## Folder layout

```
configs/                       two runtime policies: events and buying
datasets/                      source-backed calendar and travel proxy
src/procure_iq/
  api/                         active manager-only HTTP, access and request policy
  manager/                     inventory, calendar, model, risk and performance
  agents/live_feed/            event ingestion and verified storage
  ui/static/                   five-page dashboard, style, map and JS
  cli.py                       credentials, verification, import and event worker
scripts/                       data verification and isolated HTTP smoke test
tests/                         targeted manager-only regression tests
docs/                          migration, engineering and evidence
Dockerfile, docker-compose.yml  single stack
```

The original Phase 0–14 CLI, USD artifact pipeline, historical replay, old workspace, report/playbook generation, external weather collector, standalone ranking/forecast screens, saved-draft browser and manual purchase-entry workflow are absent from this release's active product. The internal ledger retains the ability to verify older approved/manual records during optional migration; those records can still be managed. Draft records remain persisted for atomic approval, without a separate UI.

## Validation and deployment boundary

See `docs/evidence/` for exact source regression and real loopback HTTP smoke results. The isolated HTTP test performs an actual model solve, confirms its purchases, changes a price, records a sale, verifies realized contribution and audit, and checks that legacy routes are absent. Provider requests are mocked for tests; no external calls or TBO transactions occur.

Docker configuration is machine-local and intentionally not Internet-facing. Docker Desktop execution and full visual browser rendering must still be checked on the user's machine; the build environment has no usable Docker daemon or browser binary. The source tests and Uvicorn HTTP smoke are not a visual or container test. No actual commercial data or agreements validate the economic assumptions. For production, obtain authorized TBO booking/search/cancellation/pricing/availability/settlement inputs, train and evaluate true commercial forecasts, integrate approved supplier APIs, expand transaction lifecycle/cancellation/refund support, validate operational security and monitoring, and use multi-user database/identity management.
