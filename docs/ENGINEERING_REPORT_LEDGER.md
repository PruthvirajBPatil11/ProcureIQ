# Engineering and production-readiness report ledger

This living record feeds the final PDF. Do not upgrade a claim without linked evidence.

| Phase | Implementation evidence | Production-readiness contribution |
|---|---|---|
| 0 | PHASE_00.md, ADRs, evidence/phase_00_* | Typed interfaces, configuration validation, CI/container definitions and liveness checks |
| 1 | PHASE_01.md, PHASE_01_DATA_CONTRACT.md, ADR 0003, evidence/phase_01_* | Validated synthetic data, reproducible ingestion, point-in-time events, integrity evidence |
| 2 | PHASE_02.md, BACKTEST_SPEC.md, ADR 0004, evidence/phase_02_* | Reproducible chronological policy comparison; explicit synthetic financial accounting and report integrity |
| 3 | PHASE_03.md, FEATURE_SPEC.md, ADR 0005, evidence/phase_03_* | Cutoff-safe features, physically separate targets, purged splits and feature provenance |
| 4 | PHASE_04.md, FORECAST_SPEC.md, MODEL_CHOICES.md, ADR 0006, evidence/phase_04_* | Reproducible trained models, held-out evaluation, interval calibration and artifact integrity |
| 5 | PHASE_05.md, OPPORTUNITY_SPEC.md, ADR 0007, evidence/phase_05_* | Explainable economic screening, reproducible case-level outcome evaluation, ranked input integrity |
| 6 | PHASE_06.md, OPTIMIZER_SPEC.md, ADR 0008, evidence/phase_06_* | Sparse integer optimization, bounded solve + feasible fallback, modeled risk constraint, exact accounting, budget sensitivity and independent proxy evaluation |
| 7 | PHASE_07.md, PLAYBOOK_SPEC.md, evidence/phase_07_* | Verified human-review playbook |
| 8 | PHASE_08.md, REPLAY_SPEC.md, evidence/phase_08_* | Cash ledger, chronological replay and simulated freeze |
| 9 | PHASE_09.md, API_SPEC.md, evidence/phase_09_* | Local read/plan API and dashboard |
| 10 / 10.1 | PHASE_10.md, PHASE_10_1.md, evidence/phase_10* | Historical event scout and separate provider polling |
| 11 | PHASE_11.md, EXPLAINABILITY_SPEC.md, evidence/phase_11_* | Gate explanations, grouped Shapley, sensitivity and constraint audit |
| 12 | PHASE_12.md, OPERATIONS_RUNBOOK.md, evidence/phase_12_* | Secured local pilot and operational checks |
| 13 | PHASE_13.md, ProcureIQ_Final_Engineering_Report.pdf | Consolidated documentation and explicit evidence boundaries |
| 14 | Rehearsal pending | Team presentation and stakeholder review |

Final report sections: executive summary; problem analysis; solution and architecture; technologies
and alternatives; data engineering; ML experiments; mathematical optimization; risk management;
interface and API; access control/audit; deployment and operations; measured tests and backtests;
limitations and business validation; conclusion.

For each phase record implementation, tooling, rationale, alternatives, actual tests, limitations,
and artifact paths. Include measured results only. Mark proposed production systems as planned.

## Phase 0 cross-platform evidence (user-reported)
Windows Python 3.12.8: pytest 25 passed, 3 subtests passed (1.49s); configuration valid and
Uvicorn application startup complete. User's Git log reported successful push of 145 files,
commit 6ff7cdc, main -> origin/main. These are user-provided terminal results, not current
hosted CI observations.

## Phase 1 evidence
See PHASE_01.md, PHASE_01_DATA_CONTRACT.md, DATA_SOURCES.md, ADR 0003, and evidence/phase_01_*.
The software now has a deterministic market generator, integrity manifest, local benchmark
adapters and chronological observable replay. External raw datasets remain pending.

## Phase 1 Windows validation (user-reported)
47 tests and 3 subtests passed (5.21 s); seven-day and 730-day worlds generated, six files verified
for each; five-event replay preview worked. Full counts matched local results exactly:
5,334,246 accepted booked units, 532,197 cancelled, 4,802,049 final confirmed; 551,880 market
observations; 1,373,235 event cohorts; 99,354 oracle rejected; 24,041 sell-out checkpoints.
Windows dataset ID aadc259b152c7b3a939f71085c943d1b9f9d6c0ea40d39d52467ba55d6a75dcb differs
from local dataset ID; aggregate reproduction demonstrated, not byte-level cross-platform identity.

## Phase 2 evidence
See PHASE_02.md, BACKTEST_SPEC.md, ADR 0004 and evidence/phase_02_*.
Four deployable-in-simulation comparison policies and an evaluation-only hindsight comparator;
365-day synthetic evaluation, 45,990 candidates, all 67 local unittest methods passed, 3/3
report files verified. No genuine strategy optimization yet.

## Phase 2 Windows validation (user-reported)
67 tests and 3 subtests passed (2.19s). Seven-day and 365-day reports generated; 3/3 report
files verified. Five full incremental contributions match local results:
0.00, 172776.97, -255145.01, -275603.40, 294121.12 USD (last is hindsight greedy only).
45,990 candidates. Windows run ID 5c89421223f5eb1ad7ea08cf9eed3ef9bd04a0e90cbcb7f1dc640f2b36c4f71a
differs from local because its source dataset identity differs. Metrics reproduced, not byte identity.

## Phase 3 Windows validation (user-reported)
85 tests and 3 subtests passed (4.35 s). 459,900 feature/label rows with 56 features;
346,500 train, 44,226 validation, 44,226 test and 24,948 purged. Both files and all rows
passed deep verification. Windows feature-set ID
915507e0af49bd270dcdde7f7b4c5f0febb506c053f87d74d0e1d226a203d021 differs from local
due to source identity and platform differences; row counts matched. Preview showed only
observed features.

## Phase 4 local evidence
PHASE_04.md, FORECAST_SPEC.md, MODEL_CHOICES.md, ADR 0006, evidence/phase_04_*.
Three learned tasks with train-only encoding, simple baselines, model selection and disjoint
validation maturity cohorts for interval calibration; held-out synthetic evaluation with
44,226 cutoff predictions, two training-only expanding-window demand diagnostics, locally
serializable models and a hash-verifiable artifact directory. All 100 unittest methods,
configuration and compilation passed; HTTP liveness 200. Price MAE improved, but intervals
over-cover; cancellation model improvement is small. No ranking, optimization, financial
return improvement, real data validation or serving readiness claimed.

## Phase 4 Windows verification (user-reported)
100 tests and 3 subtests passed in 29.28s; all seven estimators trained and 3/3 forecast
files verified. Windows forecast ID aecafbb7ae96dc91ee788050800609ad3a080427a895ff33a71bc11d67ec3bd8;
44,226 held-out predictions; counts and reported MAE/WAPE match local. User Git output confirms
main -> main, commit 36d10fc. Metric reproducibility, not byte-level artifact identity.

## Phase 5 local evidence
See PHASE_05.md, OPPORTUNITY_SPEC.md, ADR 0007 and evidence/phase_05_* for measured ranking
counts, configurable gates, synthetic independent minimum-lot evaluation and verification.
No allocations executed, no portfolio CVaR or stop-loss enforcement. This evidence supports
the identify-opportunities stage of the brief; the optimize-investment stage remains Phase 6.

## Phase 6 local evidence
630 ranked candidate rows on the first test cutoff; 282 minimum-lot qualified candidates and
1,965 eligible sizes. Default balanced $1m portfolio: 10 flights, 260 units, $22,373 committed,
$19,261.344 mean modeled incremental contribution, $12,329.14 lowest regime profit, CVaR zero.
Greedy 100 units, $8,675.90 committed, $8,137.96 expected contribution. After locking both
plans, proxy labels resulted in $18,346.50 vs $8,039.50 respectively. Default 7-budget sweep flat;
small-base sweep changes sizes/mix and saturates by $30k. Conservative stop-loss target $50k
vs $100k, same allocation here. All numbers synthetic single-cutoff, not rolling or actual trades.
Exact verifier, supplier/route/city constraints, price ceilings, brute-force solver comparison and
binding-risk golden test; see PHASE_06.md for commands. Static modeled CVaR enforced; operational
stop-loss, authentication and deployment pending.

## Phase 6 Windows version control (user-reported)
Commit 3f463c1 (feat: phase 6 portfolio optimization and risk management) pushed main -> main.
No additional local test results inferred from the push.

## Phase 7 local evidence
See PHASE_07.md, PLAYBOOK_SPEC.md, ADR 0009 and evidence/phase_07_*.
The verified Phase 6 output is rendered as a typed human-review draft (JSON/CSV/PDF);
quantities and modeled economics are preserved, without solver execution. Default $1m:
10 flights and 5 unconfirmed hotel inquiries; $5k: 6 positions including a hotel, 5 inquiries;
conservative $1m: 10 flights and reduced modeled risk cap. All three source reconciliations
and file checks passed. 172 local automated test methods passed. Review policy is illustrative,
not supplier terms. No real executions, approval or active stop-loss monitoring.

## Phase 8 local evidence
See PHASE_08.md, REPLAY_SPEC.md, ADR 0010 and evidence/phase_08_*. Rolling portfolio
ledger over 90 days (87 decision cutoffs, 3 run-off days), including matured-only label
release, fixed-holdings integer optimization, risk monitoring and simulated freeze.
Default $1m: 30 purchases, 609/571 bought/sold, $22,373 peak commitment and $42,996.48
incremental contribution. Small $5k MILP: $11,382.51 vs $10,370.96 greedy.
Severe $5k stress: 6 purchases before 2026-09-21 freeze; mark CVaR $4,423.112 vs
$500 limit; no further buys; runoff realized incremental loss $4,324.42. This shows
control activation but not a maximum-loss guarantee. No real orders, labels are proxies.
188 local test methods passed. Four independently verified decision journals.

## Phase 8 Windows validation (user-reported)
188 tests and 3 subtests passed (15.17 seconds). All three requested 90-day replays
(default, $5k normal, $5k severe stress) completed and semantic verification of all
five files succeeded. Default: 30 purchases; 609 units bought, 571 sold; incremental
contribution $42,996.48; ending cash $1,054,101.69 (matches local amounts).
Small normal: 15 purchases, 164 bought/161 sold, incremental contribution $11,340.61
(local $11,382.51). Stress: 6 purchases, 62 bought/8 sold, incremental loss $4,328.60
(local $4,324.42); ending cash $744.98; freeze on 2026-09-21 with committed capital
$4,990.98 and CVaR $4,423.112 vs $500 target; 89 frozen days; no subsequent buys.
All three runs ended with no open positions. Counts and control behavior reproduced;
small dollar differences and artifact identities mean exact cross-platform reproducibility
is not established. Cause not isolated; compare per-trade inputs/solver selections before
attributing differences. User Git terminal confirms commit 02272c3 pushed main -> main.

## Phase 9 local evidence
See PHASE_09.md, API_SPEC.md, ADR 0011, and evidence/phase_09_*. Same-origin local
FastAPI application, typed planning requests/read models, cutoff-filtered ranking with
forecast detail, actual optimizer invocation and verified human-review PDF, 20-run cap,
atomic persisted output, restart recovery, and historical replay with timeline/risk.
Full-data API verified 44,226 candidates/87 cutoffs; a new balanced $5k plan at
2026-09-20 used $4,990.98 across 6 positions; modeled expected incremental profit
$4,617.392. No execution authorization. Standard/small/stress/greedy replay journals
reconciled; stress freeze 2026-09-21. 198 cumulative local unittest methods passed.
Cold replay reads took 10.844–25.149 s in one measured run. Actual payload DOM-logic
smoke and local socket serving passed; wheel includes assets. Browser rendering,
Windows Phase 9 pytest, Docker runtime, hosted CI, and Ruff not verified. No claims of
commercial returns or public-service readiness.

## Phase 9 Windows validation (user-reported)
198 passed, 9 subtests passed in 21.16 s, one Starlette httpx deprecation warning.
Phase 9 configuration validated (hash 7289d272ba9df9024c618e15e086c2c64415c743ed8ce77a46580e06d3e0e85b).
Uvicorn served dashboard, CSS/JS, Swagger/OpenAPI, readiness, default plan, filtered
opportunities, forecast detail and standard replay, all HTTP 200. favicon.ico 404
minor; clean shutdown. User logs did not demonstrate new POST plan or PDF download
on Windows; these passed in local Phase 9 tests. Git push not confirmed.

## Phase 10 local evidence
Point-in-time Event Scout built from world and held-out ranking with explicit
review thresholds, source IDs, optional unverified operator notice adapter,
semantic reconstruction and same-origin API/dashboard. 87 cutoffs, 44,226 rows,
4 distinct synthetic visible events, 136 event-cutoff signals (131 surge, 5 disruption),
77 cutoffs with announcements, 432 matching-at-cutoff rows and 73 qualified.
Mumbai weather scenario at Sep 29 affects 18 rows; actual known timestamp
checked. Fictitious notice imported only after first-seen UTC; no synthetic
record or forecast altered. 214 local unittest methods, actual payload DOM
logic test, source corruption/semantic forgery and API cache recheck passed.
No live event feed/authentication, causal uplift or real transaction claims.
Browser rendering, Windows Phase 10, Docker runtime, Ruff and hosted CI pending.
See PHASE_10.md, EVENT_SCOUT_SPEC.md, ADR 0012, evidence/phase_10_*.

## Phase 10.1 local evidence
Real provider polling: documented PredictHQ Events (token required) and Open-Meteo
weather (explicit demo/paid mode); SQLite normalized append-only batches with UTC
retrieval, first-seen, revision, integrity audit and failure state. Separate local
GET /api/v1/live-events and Live signals UI; foreground optional schedule.
Actual no-key non-commercial Open-Meteo fetch on Dec 19, 2026 UTC: 15/15 Indian
markets, 105 daily forecast records, then verified 112 stored observations
including repeat Bengaluru. 17 batches: 16 successful weather, 1 PredictHQ
skipped (missing token). Authenticated external event records NOT retrieved, only
tested with mock provider responses. Latest API pages returned 100 and 5 records;
historical scout ID unchanged and output execution_authorized/forecasts_modified
false. Real weather + test evidence in docs/evidence/phase_10_1_*.
Cumulative 240 local unittest methods (26 new); JS actual API payload logic
passed. Windows pytest, full browser rendering, Docker, hosted CI and authenticated
commercial APIs unverified. Demo endpoint non-commercial; license review and
true point-in-time archived event data needed before calibrated demand impact or
commercial rollout. No automatic forecast update, supplier orders or public deployment.

## Phase 10.1 Windows receipt and test cleanup hotfix
User-reported pytest: 237 passed, three temporary SQLite cleanup failures
(WinError 32), nine subtests passed, one deprecation warning in 31.23 s.
All three direct SQLite test connections are now explicitly closed after the
transaction context; runtime storage is unchanged. User's verify-live-feed
reported 15 successful batches, 105 observations, 105 distinct scoped source
IDs. A subsequent polling loop retrieved seven Bengaluru weather observations
and skipped PredictHQ because its token was not configured. The new test fix
still requires Windows verification. No real authenticated event claim.

## Phase 10.1 Windows success and opt-in automatic worker
User-reported corrected Windows pytest: 240 passed, nine subtests passed,
one Starlette deprecation warning in 43.94 s. User's authentic PredictHQ
Bengaluru request on 2026-12-19T12:58:07.582402Z: batch 21 status ok,
73 normalized records, zero rejected, forecasts_modified=false,
execution_authorized=false. No token or raw provider records stored in repo.
Automatic .env credential loading restricted to two keys, environment
precedence, no evaluation; opt-in serve-live supervises a separate local
poller and loopback dashboard. Default Bengaluru/60 min, explicit weather mode.
Normal Uvicorn remains offline/read-only; no live learning or execution.
Windows launcher and scheduler/service-manager deployment not independently
verified. See PHASE_10_1.md and evidence/phase_10_1_auto_*.
New increment local evidence: 249 unittest methods passed (nine new). Local
loopback HTTP smoke started the supervised API and worker in an isolated
temporary root; empty .env correctly produced a skipped receipt, no network
request and no fabricated events, then Ctrl+C stopped both child processes.
Mocked provider request verified that .env supplied Authorization without
secret persistence. The user's earlier authenticated result, not the local
smoke, demonstrates live PredictHQ success.

## Phase 11 local evidence
Phase 11 grouped interventional Shapley uses the final public prediction bundle;
8 groups partition 56 approved inputs, 4 deterministic mature train references
matched on product type/lead, 256 coalitions (1,024 hybrid rows/candidate).
No new SHAP package/dependency, no labels read as model inputs or API pickle
loads. Full-data default sample: seven held-out candidates, three targets each,
exact additivity and saved prediction reconciliation; independent deep
recomputation reproduced explanation ID
a0c867b0eccb64108813d40af080c47f9d49746eea60261a84e973602f303816.
All 44,226 verified ranking rows passed gate/threshold/reason reconciliation:
15,709 qualified; 28,517 screened out; 37,193 minimum-lot sensitivity cases,
7,033 infeasible (no sensitivity/economic evaluation). For the local 1M default
plan: capital 22,373; expected incremental contribution 19,261.344; modeled risk
penalty 0; no purchase authorization. These are modeled synthetic values,
not actual realized profit or risk guarantees. 259 local unittest methods
passed (10 new). Actual API payload DOM logic smoke passed including explanation
panels, regenerated 5k plan, prior event/live/replay panels. No historical
artifact retraining or data alteration. Windows pytest and real-browser layout
QA, Docker/runtime and hosted CI pending. See PHASE_11.md, EXPLAINABILITY_SPEC.md,
ADR 0013, and docs/evidence/phase_11_*. Attributions are local to a small chosen
background; not global/causal features or true demand response to live events.

## Phase 12 local evidence
Production engineering builds on the existing decision-support boundary:
no retraining, no changes to ranking or portfolio economics, and no real
supplier buy authorization. Opt-in authenticated local pilot adds two
generated key-based roles, fail-closed required mode, protected planner
writes and metrics, stream body limits, origin checking, bounded
single-process request quotas, redacted audit records, and separate liveness
and readiness probes. Docker configuration removes root privilege,
restricts port exposure and mounts data read-only; exact Linux runtime
versions and CI verification gates are supplied.
275 local unittest methods passed (16 more than Phase 11), including new
secured actual plan creation and viewer denial; previous dashboard DOM
logic smoke also passed with the viewer restrictions added. Real secured
loopback Uvicorn test: 100 warm GET status requests, concurrency 4,
100 HTTP 200, zero errors; p50 255.859 ms, p95 333.876 ms, 16.04 requests/s;
cold readiness 4.281 s. Audit inspection of 109 records found no generated
access keys. Verified SQLite backup independently reproduced 17 local
batches and 112 stored observations (not the user's live PredictHQ count).
These are local functional measurements, not production load or security
certification. All 26 runtime pins matched the installed versions;
pip check and YAML parsing passed. Docker engine, hosted CI, vulnerability
scan, Prometheus scrape, Windows pytest and browser layout remain to be
validated. Public/commercial deployment requires the explicit gates in
OPERATIONS_RUNBOOK.md. See PHASE_12.md, ADR 0014 and phase_12_* evidence.

## Phase 12 Windows receipts (user-reported)
100 authenticated status requests at concurrency 4: 100 HTTP 200, zero errors,
p50 183.369 ms, p95 268.397 ms, max 300.765 ms, 21.31 req/s. Backup and
verification both reported 57 batches and 1,064 observations (639 distinct
scoped source IDs), 53 successful and four skipped batches. User's log
shows anonymous 401, planner 200, 73 PredictHQ events and seven demo-mode
weather records in the latest Bengaluru batches. These are provider snapshots
and read-only benchmarks, not proof of current supplier prices, commercial
model validity or full security readiness. Phase 12 Windows pytest was not
provided in these receipts. See evidence/phase_12_windows_reported.json.

## Phase 13 document delivery
Consolidates Phases 0-12, including 10.1, source and parameter rationale,
forecast metrics, economics, risk model, API and operations, user guide and
remaining deployment gates. No model, system runtime or real-order changes.

## Phase 14 final rehearsal evidence

275 unittest methods passed locally, including the secured draft/viewer
checks. Actual saved-artifact TestClient requests generated a six-position
$5,000 draft with $4,990.98 capital used and $4,617.392 modeled incremental
contribution, and fetched explanations, replay, historical events and stored
live signals. Node DOM-double checks passed. Stress replay froze commitments
on 2026-09-21 and all subsequent buys were zero; final proxy incremental loss
was $4,324.42. No live provider request or real transaction occurred.
Real-browser layout QA could not be executed because the installed Chromium
launcher lacked its executable. The demo/viva PDF, editable mentor script,
and blank feedback record are included. Mentor review, real-data validation,
commercial authorization, and target deployment acceptance remain pending.
No Phase 12 runtime, artifacts or economic parameters were changed.
