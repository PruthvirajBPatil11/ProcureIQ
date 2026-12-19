# Phase 9 HTTP API contract

Local single-process service, bound by default via Uvicorn to 127.0.0.1:8000.
Base path /api/v1; JSON responses unless stated. OpenAPI at /openapi.json,
interactive Swagger at /docs (its standard assets may need internet).
Decimals serialize as strings to preserve monetary precision. Dates ISO-8601,
historical decision cutoffs interpreted as UTC. Currency comes from artifact/config.
Provenance synthetic_not_tbo; no orders/approval. Trusted local filesystem only.

| Method and path | Contract |
|---|---|
| GET /health | Process liveness, never asserts optimizer readiness |
| GET /api/v1/status | Ranking verification/readiness, policy values, cities, cutoffs; presence flags for default plan, saved runs and replay artifacts (not verification of those artifacts until accessed) |
| GET /api/v1/opportunities | Required as_of (date); product_type=all/hotel/flight, city exact or empty, disposition=qualified/screened_out/all; offset 0–10000, limit 1–100 (default 15). Paginated typed ranked rows and ranking ID |
| GET /api/v1/forecasts?row_id=... | Selected row plus historical observations for same product/service date up to that row's observed_at; P10/P50/P90 forecast bounds/median, cancellation share and screening evidence |
| GET /api/v1/plans/default | Deep-verified Phase 6/7 default plan and review playbook |
| POST /api/v1/plans | Run real optimizer and publish verified playbook; persist and return 201 with run_id, plan_id, playbook_id, download_url, solver status and execution_authorized=false |
| GET /api/v1/plans/{run_id} | Reopen default or UUID hex persisted simulation after verifying current source lineage |
| GET /api/v1/plans/{run_id}/playbook.pdf | Download verified saved PDF |
| GET /api/v1/replays/{scenario} | standard/small/stress/greedy; reconstruct and return summary, daily ledger, trades and events for the saved replay |

POST example (PowerShell; creates a new saved run):
```powershell
$body = @{budget="5000"; risk_profile="balanced"; as_of="2026-09-20"} | ConvertTo-Json
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/v1/plans -Method Post -ContentType "application/json" -Body $body
```

Budget decimal 1..10m, max two fractional places; risk profile conservative,
balanced or aggressive; as_of must be a ranking cutoff; unknown fields rejected.
400-series errors: 403 cross-origin POST; 404 missing artifact/unknown run or row;
409 integrity/source mismatch or run limit; 413 missing/unbounded length or >4096
bytes; 415 wrong content type; 422 invalid contract; 429 another solve running.
503 indicates unavailable policy config; plan generation failures return 409. Host middleware rejects
untrusted Host. Readiness is separate from liveness. Origins/hosts are not
authentication. Do not open public access.

Fixed paths relative to PROCURE_IQ_ROOT (default current directory):
- ranking data/processed/opportunities/ranking-v1
- features data/processed/features-v1
- default data/processed/plans/plan-v1 and data/processed/playbooks/playbook-v1
- replays data/processed/replays/{replay-v1,normal-small-v1,stress-v1,greedy-small-v1}
- generated data/processed/dashboard/runs/{run_id}/{plan,playbook}

PROCURE_IQ_RUNS_DIR may override only the run directory within the configured
workspace. Docker definition uses read-only prior data and a separate persistent
named volume for runs. Its runtime is unverified. Never give the application
untrusted local filesystem or configuration access. Cache keyed by checked stat
signatures; independent semantic verifiers serve as the source of truth.

## Phase 10 extension
GET /api/v1/events?as_of=YYYY-MM-DD returns the verified single-cutoff watchlist
(see EVENT_SCOUT_SPEC.md). /api/v1/status includes event_scout_present (presence
only); forecast and opportunity rows now include known_event_count. The dashboard
uses data/processed/events/scout-v1 by default. No external URL requests are
made and no notice write endpoints are provided. Use local reviewed CLI import.

## Phase 10.1 live extension
GET /api/v1/live-events (city, provider, offset, limit) reads verified current stored
provider snapshots; separate from historical /api/v1/events. Status includes
live_feed_present. See LIVE_FEED_SPEC.md. Fetch is deliberately a local operator CLI,
not a browser-accessible credential or write endpoint.

## Phase 11
GET /api/v1/explanations/opportunity?row_id=... supplies threshold evidence,
central-case sensitivity and optional persisted grouped-attribution data.
Plan responses also include objective and constraint headroom.
See EXPLAINABILITY_SPEC.md. API never deserializes model files.

## Phase 12
Required mode protects all non-probe endpoints via generated Basic role keys.
Viewer: GET/HEAD except metrics; planner: GET/HEAD plus bounded simulation POST.
Status adds access_mode, role and can_generate. /ready (200/503) checks planning
dependencies and writable output; /health remains liveness. /metrics provides
bounded route/status-class counters and duration sum/count (planner only).
All application HTTP responses carry X-Request-ID and security headers.
Local mode refuses nonloopback client addresses. No execution endpoint exists.
