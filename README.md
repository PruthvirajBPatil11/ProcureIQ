# H7.3 — Simplified manager buying workflow (current)

The Buying page exposes only period, INR budget, destination and risk preference. Every manager-generated plan automatically runs History-based ML, mock supplier quote/timing/price optimization, the bounded event-sensitivity assessment and whole-portfolio risk checks. An eligible fresh event may add up to 10% assumed favorable-scenario demand; the no-event gate still applies. Earlier engines are retained in the technical API and historical comparison, not offered as manager controls. The purchase cards retain full verified reasoning, quote expiry and suggested gross asking price. No-buy and watchlist-only outcomes are legitimate. Explicit simulated purchase approval is mandatory. No model retraining, data changes or real execution.

The preceding phase notes below describe their historical release behavior.

# H7 — Manager operations and final pilot verification

**Merge-only update to H6/H6.1.** Preserves the five-page interface, all demand engines, quote/risk controls, historical data, state and credentials. Adds verified online ledger backup and offline verification, operational component status, protected metrics, bounded container logs, H6 reference (collapsed under Performance & Insights), expanded cross-platform CI and restart/backup acceptance. See [production pilot runbook](docs/PRODUCTION_RUNBOOK.md). No real supplier execution or commercial validation. H7 Docker startup and browser review must be verified locally.

# H6 — Held-out historical procurement replay

**Merge-only offline validation update to H5.** Compare buy-none, historical seasonal greedy, original simulator (neutral historical index), and History-based ML on identical synthetic held-out service dates at four leads. Retains H4 quote/lot/price checks, H5 cash/exposure/risk controls, reconstructs point-in-time features and independently settles simulated inventory. No dashboard or ledger changes, no automatic purchases, no new packages. Run `python scripts/replay_procurement.py`; see [H6 replay methodology and limitations](docs/HISTORICAL_REPLAY.md). No claim of commercial performance.

# H5 — Whole portfolio and existing inventory risk

**Merge-only update to H4.** All new purchase plans now include every open inventory lot, even outside the selected city and horizon. The solver keeps existing new-budget/exposure limits, adds combined no-event CVaR and severe-stress limits, blocks preexisting breaches and independently revalidates the portfolio at approval. No new dependencies, dataset generation, schema change or real supplier transactions. Existing approved receipts remain readable; regenerate drafts made before H5. See [H5 design and run instructions](docs/PORTFOLIO_RISK.md).

# H4 — Supplier quotes, timing and selling price intelligence

**Merge-only update for H3.** The Buying page enables mock supplier quotes, lot/expiry checks, three bounded gross selling-price alternatives, a no-event acquisition ceiling, and a buy-now versus conditional wait watchlist. Earlier ML, H2, original simulation and H3 optional event sensitivity remain available. Confirmed simulated purchases use the chosen quote and recommended ask; no real transaction or automatic supplier repricing. No new dependencies or data generation. See [H4 design and instructions](docs/SUPPLIER_TIMING_PRICING.md).

# H3 — Opportunity ranking and live-event sensitivity

**Merge-only update for H2.** Buying now ranks product/date opportunities by expected return, downside and synthetic-trained scarcity, with historical quote headroom as a penalty, not real availability. A separate, off-by-default History-based ML checkbox can test up to 10% provisional demand upside from fresh, exact matched provider events. Unchanged adverse scenarios, no-event risk-adjusted gates, source revalidation and an independent approval audit keep the workflow simulated. No new dependencies, models, or dataset downloads. See [H3 design and run instructions](docs/OPPORTUNITY_INTELLIGENCE.md).

# H2 — History-based probabilistic demand forecasting

**Merge-only update.** The Buying page now defaults to **History-based ML (demo)**. Earlier ML and Original simulation remain available. The new model uses H1 archived synthetic commercial records: booking/search patterns, look-to-book, cancellation/stockout signals, indicative prices and calendar features. It returns demand and price quantiles, an indicative procurement cost, a cancellation proxy and a future stockout/blocked-demand score. All models still feed the same INR portfolio constraints and manual simulated approval. No retraining or new runtime dependencies are needed.

Read [H2 design and results](docs/ADVANCED_FORECASTING.md). This is a synthetic-trained forecast, not live TBO demand or supplier availability. A plan may correctly be empty. Do not delete your old files, database, credentials or Docker volumes.

# H1 — Hackathon commercial data foundation

This merge-only update adds verified synthetic commercial history with searches, booking requests, cancellations, sold-out observations, retail prices and mock supplier quotes for the existing 15 markets. It also supports deterministic individual synthetic event exports. H1 itself left the Buying UI and models unchanged; H2 now adds a separate forecasting engine. Read [the completion plan](docs/HACKATHON_COMPLETION_PLAN.md) and [the commercial history guide](docs/COMMERCIAL_HISTORY.md).

Verify the H1 data with `python scripts/commercial_history.py verify`; if you used the small local-generator patch, follow docs/H1_LOCAL_GENERATOR.md to generate it first. H2's pre-trained artifact can run without regenerating H1. No real supplier or TBO commercial records are included.

# ML forecasting update — Clean Manager

**Merge-only patch for the existing named-hotels/Groq clean manager project.** No old Phase 0–14 dependencies or extra pages. Keep your existing Docker Compose, .env, .git, state and volumes. The earlier ML remains selectable; choose **Original simulation** to use the original forecasting rules. All modes use the same risk optimizer, audit and confirmation controls.

After copying the patch into the existing clean folder, run `docker compose up -d --build`. No additional training or packages are required to use the bundled model.

See [the ML model guide](docs/ML_FORECASTING.md) for the dataset, training parameters, held-out metrics, reproducible retraining and limitations.

# Named hotel catalog and Groq explanation update

This update retains the five manager pages, INR, existing SQLite accounts and manual confirmation. It replaces generic hotel offers with 45 preselected, real named properties (three per market), expands calendar-based travel-date choices, and provides a plain-language explanation for every new proposed purchase.

**Run:** copy the ZIP contents into the existing clean project. Keep your existing `.env`, `.git`, `wheelhouse/`, local state, and Docker volumes. Add the following optional lines to `.env` (do not commit the key):

```dotenv
GROQ_API_KEY=
GROQ_MODEL=llama-3.3-70b-versatile
PROCURE_IQ_PORT=8000
```

If the previous project is already using port 8000, set `PROCURE_IQ_PORT=8001`. Keep the PredictHQ token if configured. Start/rebuild with `docker compose up -d --build`. See [catalog and explanation design](docs/NAMED_HOTELS_AND_GROQ.md) for provenance, limitations, and test guidance.

# ProcureIQ

**A manager-first travel procurement workspace.** One application, five pages, INR throughout.

This is a **standalone replacement**, not another overlay. It does not use the old USD artifact pipeline, historical replay dashboard, old simulations, optional LLM server, or old phase CLI. Do not merge it into the old folder.

## Start (Windows Docker Desktop)

1. Keep your existing `E:\ProcureIQ` folder as a backup. If its containers are running, stop them from that folder using `docker compose down` (do not use `-v`). If an old Uvicorn terminal still occupies port 8000, stop it with Ctrl+C.
2. Extract this ZIP to a **new folder** such as `E:\ProcureIQ-Clean`. Open PowerShell in the folder containing `docker-compose.yml`.
3. Optional: if you want live events, copy `.env.example` to `.env` and privately enter the existing PredictHQ token. Read the provider quota note below. Never put credentials in source control.
4. Run one command:

```powershell
docker compose up -d --build
```

Open **http://localhost:8000**. The Home page is the default. No model-training commands, data generation or legacy artifacts are required for inference.

The first start generates a unique persistent local login, rather than a hardcoded password. Retrieve it once:

```powershell
docker compose exec api python -m procure_iq.cli credentials
```

Enter the printed planner username and password into your browser's login prompt. The app is bound to localhost only. Your login and transactions persist through restarts; do not delete the Docker volumes. To stop: `docker compose down`. For status: `docker compose ps`.

If Docker's PyPI connection is unreliable, copy your already downloaded **Linux Python 3.12** wheelhouse directory from the previous build into this new folder. The Dockerfile attempts that wheelhouse, then uses TLS-verified package downloads if the cache is absent or incomplete. Do not copy a Windows virtual environment. No old Docker image or compose override is required.

## The manager's workflow

| Page | What to do |
|---|---|
| Home | Set opening budget once. Check available cash, committed inventory cost and unsold rooms/seats. Review upcoming event alerts. |
| Buying | Pick next week, next month, next 3 months or next year; select city and risk preference, enter budget, and find purchases. History-based ML, mock supplier timing/price optimization, and bounded event sensitivity run automatically. Review the card justification, downside and price/timing, then explicitly confirm the simulated purchase. For a dated event, click Plan to focus on its travel date. A broad or stale event record uses only the selected period. Earlier engines remain for technical evaluation, not manager selection. |
| Inventory & Pricing | Manage unsold rooms/seats; change asking prices, record completed simulated sales and write off remaining inventory after service date. The app does not operate a real sales channel. |
| Audit Log | Historical purchases by default; switch filter to see price changes, sales, expiry or the full transaction log. |
| Performance & Insights | See realized profit/loss, expiry costs and actual net cash receipts. Read market-specific next-purchase suggestions. |

A recommendation **does not spend money**. Confirming the recommendation commits simulated purchase quantities and reduces the available cash. Recorded sales return net proceeds. Asking-price edits are audited but are not sales. Expiry writes off unsold cost. The system learns conservatively from comparable completed optimized purchases when enough evidence exists.

The map shows the 15 markets; red lines indicate elevated *historical monthly passenger seasonality*, not live flight demand. Orange circles indicate local calendar/provider events to review. Selecting a map city filters the plan. Sources and estimated/unconfirmed dates are labeled.

### Data and live events

Bundled, hash-verified calendar (2024–2028) and DGCA-derived historical passenger observations. No TBO private booking, inventory or quote data has been provided. All actual recommended supplier offers are generated simulations in INR. A dated event focus chooses that service date. The ML mode uses overlapping calendar categories whose effects are learned from synthetic bookings; the original simulation uses the date as context only. Neither validates real festival uplift.

The event-worker checks all 15 configured markets every six hours **only if a PredictHQ token is present**. Provider request count can multiply by pages/retries; confirm your API quota, contract and usage permissions first. Failed, incomplete, stale or unavailable feeds are identified; the calendar remains available. Live provider lookup covers a limited 45-day window, not a guarantee that every event is captured. On-screen event information refreshes every minute while Home/Buying is open. There is no external email, push or SMS service. No weather collector or weather dashboard runs.

Add/change token privately in `.env`, then run `docker compose up -d --build` again. Never share your token or generated credentials.

### Existing inventory
Fresh installations start empty. The old folder and its Docker volume are not modified by this release. To carry over **only the new INR manager ledger**, follow [docs/MIGRATION.md](docs/MIGRATION.md). Do not import old USD generated artifacts. The import refuses to overwrite a populated ledger.

### Verification for development

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -q
python scripts/market_calendar.py verify
python scripts/smoke_http.py
```

The HTTP smoke test runs against isolated temporary state, no API token or commercial provider calls. For a non-Docker local server, run:

```powershell
python -m uvicorn procure_iq.api.main:create_app --factory --host 127.0.0.1 --port 8000
```

In another terminal use `python -m procure_iq.cli credentials` and open the same URL. Local state is stored in ignored `data/manager/`; Docker state is stored in a separate named volume.

## Scope and safety

Risk limits, estimated profit and loss scenarios are **models**, not real-world guarantees. The feedback engine corrects assumptions using manager-recorded simulated outcomes; it is not calibrated against real TBO sales. No actual supplier bookings, payments, automatic pricing execution or authenticated TBO integrations. There is no separate LLM requirement: the reasoning is deterministic from the verified plan and accounting facts. This is a functional local pilot, not a validated commercial procurement deployment.

Read [docs/ENGINEERING.md](docs/ENGINEERING.md) for data/algorithm choices, validation, limitations and the clean code layout.
