# Phase 14 - Mentor demonstration and rehearsal (three presenters)

Allow 12–15 minutes for a demonstration, plus 5 minutes for feedback. The
three-presenter division assumes you and the two friends mentioned earlier.
The final engineering report explains the full architecture; this guide is
the practical speaking and click sequence. All three should understand the
entire input → forecast → ranking → plan → replay → review workflow.

## Before the meeting

Use an existing fully generated and verified Phase 12 workspace. Merge the
Phase 14 docs without deleting existing data, .venv, .git, .env or .private.
On a fresh clone follow the setup guide for all artifact generation; do not
build the 730-day world or retrain during the meeting.

```powershell
cd E:\ProcureIQ
.\.venv\Scripts\Activate.ps1
python -m pytest -v
procure-iq verify-ranking data/processed/opportunities/ranking-v1
procure-iq verify-playbook data/processed/playbooks/playbook-v1
procure-iq verify-replay data/processed/replays/stress-v1
procure-iq verify-event-scout
procure-iq verify-live-feed
procure-iq serve-live --secure --weather-mode demo
```

The live-feed check requires a previously created journal. If credentials have
not been provisioned, run `procure-iq init-access` once before starting.
Open http://127.0.0.1:8000 and sign in as planner using the matching generated
local key; keep keys and .private/credentials.json out of screen sharing.
Use /ready to confirm verified dependencies; /health only checks liveness.
Stop any previous server first. Weather demo mode is non-commercial. If
provider network access fails, show the saved observations and their
actual freshness/skipped status instead of claiming an update. If the
poller cannot run, use the secured offline API in the same PowerShell:

```powershell
$env:PROCURE_IQ_AUTH_MODE = "required"
python -m uvicorn procure_iq.api.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

Do not disable authentication or verification to make a demo appear successful.
Open the stress replay before the meeting so cold verification does not delay
the presentation. Keep local PDFs and saved summary receipts open as fallback.
Ctrl+C stops the launcher or Uvicorn.

## Presenter 1 — business, data and ML (4 minutes)

"Imagine a travel intermediary deciding whether to reserve seats and rooms
before the actual bookings come in. Buying too much creates unsold inventory;
buying too little loses opportunities. ProcureIQ estimates demand and prices,
screens opportunities and proposes budget-aware draft purchases."

Use Data & Evidence and the engineering report. Explain the reproducible
730-day synthetic world, 126 products, 1,373,235 booking cohort records,
551,880 market observations and 459,900 feature rows. These are generated,
not TBO bookings. Optional historic-data adapters exist; real supplier
history has not been ingested. PredictHQ/Open-Meteo are separate advisory feeds.

We selected 56 features for temporal context, booking pace, quotes, capacity,
searches, cancellations and known events. Five lead checkpoints are 45, 30,
14, 7 and 3 days to service; split by time with a purge gap to avoid leakage.
HistGradientBoosting handles nonlinear features and missing numeric values;
quantiles provide uncertainty, and validation calibration is separate.
Demand MAE falls from 4.410 to 2.996 units; price MAE from $5.335 to $2.480
on synthetic held-out evaluation. P10/P50/P90 mean low, median and high
forecast quantiles, not three certain outcomes.

## Presenter 2 — ranking, optimizer and playbook (5 minutes)

1. Opportunities: initial cutoff 2026-09-20, qualified, all types. Select the
   first row f-08-07:2026-10-20:30. Explain the gate checks, minimum-lot
   scenario profit, risk-adjusted score, demand and price quantiles, and
   selected-row group attribution. Switch to Screened out and explain a failed
   gate. Screening does not decide portfolio quantities.
2. Portfolio planner: budget 5000 USD, balanced, 2026-09-20. Generate a draft.
   The archived local example uses $4,990.98, leaving $9.02, with six positions
   and modeled incremental contribution $4,617.392. Values may differ on
   another environment. Explain integer lots and why capital is not forced
   into weak opportunities. The $500 modeled risk target is 10% of budget,
   not a guarantee. CVaR assesses the average of the modeled worst-loss tail.
3. Review the quantity, supplier cost, standalone ceiling, service date and
   buy-by checkpoints. Download and open the PDF. Do not call it an order.
   MILP jointly chooses integer quantities under capital, concentration,
   availability and scenario risk constraints. The output is a human-review
   draft and must never be sent to a supplier automatically.

## Presenter 3 — risk, events and operations (4 minutes)

1. Market Replay: Stress scenario; wait for verification, then scrub to
   2026-09-21. Local evidence shows projected CVaR $4,423.112 vs $500 target.
   The journal freezes new commitments that day and all later buys are zero.
   Outstanding positions still settle; the local final incremental loss is
   $4,324.42. This shows why stop-loss is a policy, not a guaranteed loss cap.
2. Event intelligence: select 2026-09-29 / Disruption review / Mumbai.
   Compare cutoff 2026-09-28; the announcement is not yet known. Historical
   event records are synthetic, not news. Live signals: Bengaluru, all
   providers. Explain ingestion time, provider provenance, freshness and
   skipped status. User Windows logs reported 73 real PredictHQ records
   and seven demo-weather records in the latest batches. Neither feed
   modifies the historical model or authorizes procurement.
3. Data & Evidence: readiness, artifact IDs, limitations. Explain FastAPI,
   local credentials, viewer/planner roles, verified SQLite backup, local
   audit and Docker/CI configuration. The previous user-run localhost
   benchmark gave 100/100 HTTP 200 and p95 268.397 ms at concurrency four.
   This is a small local read benchmark, not a production SLA. The final
   regression suite passed 275 local tests. No public deployment is proven.

## Discussion (5 minutes)

Ask the mentor to validate the decision problem, legal data access and
business assumptions. Ask what historical demand/quotes and contract terms
are essential; what financial and model metrics matter; who owns limits,
review and approval; and which improvements should come first. Capture
answers and owners in MENTOR_FEEDBACK_TEMPLATE.md. No feedback is pre-filled.

## Fallbacks and scope boundaries

If a live call fails, use actual stored provider receipts (show freshness).
If optimization is slow or a generated artifact is missing, show the
verified default playbook and archived screenshots/evidence where available;
describe that you are showing recorded output. The engineering report is
a presentation fallback, not evidence of a new live run. Do not present
synthetic history as an actual TBO transaction dataset; do not claim
forecast improvement from live feeds or profit from real purchase orders.
Real data access, pilot validation, commercial licenses, independent
security testing, target deployment and browser/device QA remain open.
