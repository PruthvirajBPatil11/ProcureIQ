
# ProcureIQ
Risk-aware travel inventory planning for TBO hackathon PS2.

**Status: Phase 12 — secured local pilot, explainable decisions and live provider fetching.** Includes all earlier
phases, verified forecasts and rankings, budget-sensitive optimization, human-review
playbooks, rolling cash/holdings replay and simulated risk freeze. A same-origin FastAPI
application serves the dashboard and versioned artifact/plan endpoints, with a
point-in-time event watchlist and optional operator notice import. Real supplier
connectivity, approval, authentication and public deployment remain pending.
External benchmark files are not bundled.

## Quick start
Requires Python 3.12 and, for Make targets, GNU Make. The default synthetic demo works without external files.

```bash
python -m venv .venv
source .venv/bin/activate       # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e '.[dev]'
make check
```

Without Make: `python -m pytest` and `procure-iq validate-config`.

Change the policy without changing the code:
```bash
procure-iq validate-config --risk-profile configs/risk_profiles/conservative.yaml
```

The CLI reports a policy target, not a measured risk or profit result.

## Phase 9 dashboard (local)
```bash
python -m uvicorn procure_iq.api.main:app --host 127.0.0.1 --port 8000
# in another terminal:
curl http://127.0.0.1:8000/health
```
Open **http://127.0.0.1:8000** in a browser. No Node server or CDN dependency is required
for the dashboard. `/docs` exposes OpenAPI documentation (Swagger assets may require
internet); `/api/v1/status` checks ranking readiness. `/health` is process liveness only,
with `planner_available: false`. Preserve the Phase 5 ranking, Phase 7 default playbook and
Phase 8 replay artifacts in `data/`; missing artifacts are reported, never fabricated.
See [Phase 9](docs/PHASE_09.md) and [API specification](docs/API_SPEC.md).

Optional Docker definition (not verified in this phase; requires Docker Engine and Compose,
and existing data readable by the container user):
```bash
docker compose up --build
```

## Design
Core contracts, explicit registries and validated YAML preserve a single interface for synthetic
and eventual supplier data. See [architecture](docs/ARCHITECTURE.md),
[scope](docs/SCOPE.md), [decision log](docs/adr/0001-modular-monolith.md) and
[phase evidence](docs/PHASE_00.md). Modules with no implementation are reserved for future phases.

## Build sequence
0 scaffold; 1 data adapters and simulation; 2 baselines and backtest; 3 features; 4 forecasts;
5 ranking; 6 optimizer; 7 playbook; 8 live replay; 9 API/dashboard; 10 event scout;
11 explanations; 12 hardening; 13 final docs; 14 rehearsal.

Production features are gated by evidence. Real supplier data, licenses, authentication, access
controls, financial/business review and deployment verification are prerequisites to a real pilot.

## Phase 1 commands (Windows, macOS, Linux)
After updating the source, refresh the editable package:
```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq generate-world --days 7 --out data/synthetic/smoke-v1
procure-iq verify-world data/synthetic/smoke-v1
procure-iq replay-preview data/synthetic/smoke-v1 --limit 5
procure-iq generate-world --out data/synthetic/world-v1
procure-iq verify-world data/synthetic/world-v1
```

Output paths must not already exist. Full history uses 24 calendar months, and compression/runtime
vary by hardware. The local dataset is git-ignored; regenerate it instead of committing it.

Optional licensed local benchmark calibration:
```powershell
procure-iq calibrate --hotel data/raw/hotel_bookings.csv --flight data/raw/Clean_Dataset.csv --license-reviewed --out data/interim/calibration.json
procure-iq generate-world --calibration data/interim/calibration.json --out data/synthetic/calibrated-v1
```
Only attest after reviewing rights to the actual files. Run with either --hotel or --flight if
only one file is available. See [dataset contract](docs/PHASE_01_DATA_CONTRACT.md).

## Phase 2 — Compare baseline strategies
Keep your existing Phase 1 full world (730 days); there is no need to regenerate it for this phase.
```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq backtest --dataset data/synthetic/world-v1 --eval-days 7 --out data/processed/backtests/smoke-v1
procure-iq verify-backtest data/processed/backtests/smoke-v1
procure-iq backtest --dataset data/synthetic/world-v1 --out data/processed/backtests/baseline-v1
procure-iq verify-backtest data/processed/backtests/baseline-v1
```
Expected 67 automated tests; short evaluation still needs the full world for comparison history.
If output exists select a different --out instead of overwriting. Results: backtest.json,
metrics.csv, daily.csv, trades.csv. See [Phase 2](docs/PHASE_02.md) and
[accounting assumptions](docs/BACKTEST_SPEC.md). Results describe only synthetic conditions.

## Phase 3 — Feature engineering
Keep the existing generated 730-day world and backtest results.
```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq build-features --dataset data/synthetic/world-v1 --out data/processed/features-v1
procure-iq verify-features data/processed/features-v1 --deep
procure-iq preview-features data/processed/features-v1 --limit 2
```
Expected 85 automated tests. Full feature generation can take a few minutes. If output already
exists, select a new --out instead of overwriting it. Two compressed CSVs plus feature_manifest.json
are generated. See [feature contract](docs/FEATURE_SPEC.md) and [Phase 3](docs/PHASE_03.md).
A `--days 7` preview is allowed but still scans the earlier history and is not training-ready.

## Phase 4 — Probabilistic forecasting
Keep the existing verified full Phase 3 features. Do not rebuild the world or features.
```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq train-forecasts --features data/processed/features-v1 --out data/models/forecast-v1
procure-iq verify-forecasts data/models/forecast-v1
procure-iq forecast-preview data/models/forecast-v1 --limit 2
Get-Content data/models/forecast-v1/metrics.json
```
The training command performs a deep feature/label audit, fits candidates, selects on validation,
calibrates intervals separately and evaluates locked models on the held-out test set. Runtime
depends on CPU and memory (four CPU threads configured); a longer wait during fitting is normal.
The output directory must not exist. See [Phase 4](docs/PHASE_04.md),
[forecast contract](docs/FORECAST_SPEC.md), and [model choices](docs/MODEL_CHOICES.md).
Model artifacts and predictions are generated locally and intentionally git-ignored.
Never load an untrusted joblib artifact; hashes detect corruption but do not establish trust.

## Phase 5 — Opportunity ranking

Keep the full Phase 1 world, Phase 3 features and Phase 4 forecasts; no retraining required.
```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq rank-opportunities
procure-iq verify-ranking data/processed/opportunities/ranking-v1
procure-iq ranking-preview data/processed/opportunities/ranking-v1 --limit 3
procure-iq evaluate-ranking
```
The defaults reuse the existing world, features and forecasts. For another risk profile:
```powershell
procure-iq rank-opportunities --risk-profile configs/risk_profiles/conservative.yaml --out data/processed/opportunities/ranking-conservative-v1
```
If ranking/evaluation output exists, use a new output path; --ranking identifies an alternate
ranking for evaluation. Expect 126 automated tests and all 44,226 test rows screened on the default
world. A qualified row is suitable for simulated review, not a purchase. No portfolio allocation.
All output data is git-ignored; measured evidence, configs and code are tracked.
See [Phase 5](docs/PHASE_05.md) and [opportunity contract](docs/OPPORTUNITY_SPEC.md).


## Phase 6 — Portfolio optimization

Keep the generated Phase 5 ranking and earlier artifacts. The optimizer re-screens all raw
paired observations at one verified cutoff for the requested budget and risk profile.
```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq optimize-portfolio
procure-iq verify-plan data/processed/plans/plan-v1
procure-iq plan-preview data/processed/plans/plan-v1
procure-iq evaluate-plan
procure-iq budget-sweep
procure-iq verify-plan data/processed/plans/sweep-v1
procure-iq budget-sweep --budget 10000 --out data/processed/plans/sweep-low-v1
procure-iq verify-plan data/processed/plans/sweep-low-v1
Get-Content data/processed/plans/sweep-low-v1/budget_summary.csv
procure-iq optimize-portfolio --risk-profile configs/risk_profiles/conservative.yaml --out data/processed/plans/plan-conservative-v1
```
For mixed hotel/flight example: `procure-iq plan-preview data/processed/plans/sweep-low-v1 --budget 5000`.
Select another cutoff with --as-of YYYY-MM-DD. Output paths must not exist. Use smaller budget
sweep to see capital constraints; the default $250k–$3m sweep is flat for the first snapshot
because size/position limits bind. Zero modeled CVaR is not a loss guarantee. All outputs are
synthetic; real data validation and live controls remain required.
See [Phase 6](docs/PHASE_06.md), [optimizer contract](docs/OPTIMIZER_SPEC.md).

## Phase 7 — Procurement playbook

Keep your verified Phase 6 plan files. No retraining, reranking or re-optimization required.
```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq generate-playbook
procure-iq verify-playbook data/processed/playbooks/playbook-v1
Invoke-Item data/processed/playbooks/playbook-v1/playbook.pdf
```
For a mixed hotel/flight example from the existing small budget sweep:
```powershell
procure-iq generate-playbook --plan data/processed/plans/sweep-low-v1 --budget 5000 --out data/processed/playbooks/playbook-mixed-v1
procure-iq verify-playbook data/processed/playbooks/playbook-mixed-v1 --plan data/processed/plans/sweep-low-v1
Invoke-Item data/processed/playbooks/playbook-mixed-v1/playbook.pdf
```
Expected 172 tests. Export requires a verified source plan; verification requires that same
plan directory. Output directories must not exist; use a different --out for another export.
The JSON is the canonical machine-readable draft; CSV summarizes positions and PDF is for
human review. Timing and review triggers are illustrative policy, not negotiated terms.
No purchase is authorized. See [Phase 7](docs/PHASE_07.md) and [playbook contract](docs/PLAYBOOK_SPEC.md).

## Phase 8 — Rolling portfolio replay (historical simulation)

Keep the earlier full ranking and features. No retraining or rebuilding is necessary.
```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq live-replay
procure-iq verify-replay data/processed/replays/replay-v1
Get-Content data/processed/replays/replay-v1/summary.json
```
Compare a capital-constrained normal run and a deliberately stressed run at the same budget:
```powershell
procure-iq live-replay --budget 5000 --out data/processed/replays/normal-small-v1
procure-iq verify-replay data/processed/replays/normal-small-v1
procure-iq live-replay --budget 5000 --settings configs/replay_stress.yaml --out data/processed/replays/stress-v1
procure-iq verify-replay data/processed/replays/stress-v1
Get-Content data/processed/replays/stress-v1/summary.json
Select-String -Path data/processed/replays/stress-v1/events.jsonl -Pattern "stop_loss_freeze"
```
Optional: `procure-iq live-replay --policy greedy --budget 5000 --out data/processed/replays/greedy-small-v1`.
Use `--days 7` for fewer decision days; subsequent forecast checkpoints still update held positions
during run-off, and all purchases are settled. `--start` accepts a verified cutoff date.
Each output destination must be new. Stress date in the example targets the default world.
Artifacts: daily.csv, trades.csv, events.jsonl, decisions.json, summary.json and replay_manifest.json.
A freeze prevents new commitments, not losses on already-held non-releasable inventory.
See [Phase 8](docs/PHASE_08.md) and [replay contract](docs/REPLAY_SPEC.md).

## Phase 10 commands
Keep the existing world and ranking. No retraining required.
```powershell
procure-iq scout-events
procure-iq verify-event-scout
procure-iq event-preview --as-of 2026-09-29
python -m uvicorn procure_iq.api.main:app --host 127.0.0.1 --port 8000
```
Open the Event intelligence tab at http://127.0.0.1:8000. For a separate
fictitious example notice import, see [Phase 10](docs/PHASE_10.md).
The external notice adapter is manual and assertions are unverified;
no live news feed, automatic forecast adjustments or order authority.
See [event scout specification](docs/EVENT_SCOUT_SPEC.md).

## Phase 10.1 live market feed
Keep your provider token in the git-ignored project-root `.env` using
`PREDICTHQ_TOKEN=your_actual_token`. The polling code reads it directly; exported
environment variables take priority. From the repository root, start the dashboard
and the automatic live worker together (Bengaluru, hourly, explicit non-commercial demo weather):
```powershell
procure-iq serve-live --weather-mode demo
```
Use `--city Mumbai` (repeat to select more) or `--all-cities` only after checking
provider quota. Ctrl+C stops both local child processes. Standard Uvicorn remains
read-only and does not start a worker. Refresh the Live signals tab to read the
latest stored snapshot. One-shot commands still work without a manual shell export:
```powershell
procure-iq fetch-live-events --city Bengaluru --providers weather --weather-mode demo
procure-iq live-feed-status --city Bengaluru
procure-iq verify-live-feed
```
Open the Live signals tab at http://127.0.0.1:8000.
Demo weather endpoint is non-commercial only; an authenticated PredictHQ account
is required for event records, commercial weather uses a separate endpoint/key.
See [Phase 10.1](docs/PHASE_10_1.md) for credential setup, optional periodic polling,
provider terms and measured real weather results. Live data never enters the
historical model or optimizer automatically. Database is local and git-ignored.

## Phase 11 explainable decision intelligence
```powershell
procure-iq build-explanations --trust-local-artifact
procure-iq verify-explanations --deep --trust-local-artifact
procure-iq explain-plan
procure-iq serve-live --weather-mode demo
```
Opportunities: inspect numeric screening evidence, grouped Shapley explanations
for the offline-selected rows, and price/demand sensitivity. Portfolio planner:
inspect exact objective and constraint headroom. The API reads only verified
artifacts; building attributions requires a trusted local Phase 4 model. See
[Phase 11](docs/PHASE_11.md) and [explanation spec](docs/EXPLAINABILITY_SPEC.md).


## Phase 12 — Secure local pilot
```powershell
procure-iq init-access
procure-iq serve-live --secure --weather-mode demo
```
Use planner or viewer plus the matching generated key from the ignored local
.private/credentials.json file. No plaintext keys are printed. Never commit .env
or .private. Existing localhost-only unauthenticated demo remains available.
Readiness: /ready; operations metrics: /metrics (planner). For backup and Docker,
see [Phase 12](docs/PHASE_12.md) and [operations runbook](docs/OPERATIONS_RUNBOOK.md).
The production-engineering profile is not a public deployment; actual Docker,
hosted CI, security scans and Windows verification remain open.

## Phase 13 - Engineering report and delivery

The documentation-only release includes [the final engineering report](docs/ProcureIQ_Final_Engineering_Report.pdf)
and [Phase 13 guide](docs/PHASE_13.md). The runtime remains the secured Phase 12
application. Existing generated data and credentials should be preserved; no
retraining or reinstall is needed for this documentation-only phase. Next:
presentation rehearsal and stakeholder review (Phase 14).

## Phase 14 - Final presentation and stakeholder handoff

Open [the demo and viva guide](docs/ProcureIQ_Demo_and_Viva_Guide.pdf) for the
three-person presentation, dashboard workflow and technical questions.
Use [the editable demo script](docs/MENTOR_DEMO_GUIDE.md) and
[feedback template](docs/MENTOR_FEEDBACK_TEMPLATE.md) during the mentor meeting.
See [Phase 14](docs/PHASE_14.md) for validation and outstanding deployment gates.
The Phase 12 runtime is unchanged; preserve local data and private credentials.
