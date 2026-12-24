# ProcureIQ

**Data-driven travel inventory procurement for the TBO VoyageHack challenge.**

ProcureIQ helps a travel procurement manager decide which hotel room-nights and flight seats to pre-buy, how many to buy, when to buy them, and how much to pay. It combines historical demand forecasting, market and event intelligence, supplier-offer evaluation and risk-aware budget allocation in one manager workspace.

**Status:** Working, locally deployable decision-support prototype. Commercial booking history and supplier offers are simulated; no real purchases, reservations, payments or supplier price updates are executed.

## What it solves

Buying inventory too early ties up capital; buying too little can leave potential demand unserved. ProcureIQ evaluates both the opportunity and the downside before recommending a purchase. A manager can set a maximum INR budget, choose a planning period and risk preference, and review the proposed inventory with an explanation before approving a simulated purchase.

| Hackathon objective | How ProcureIQ addresses it |
| --- | --- |
| Predict demand | History-based quantile gradient boosting estimates remaining booking requests, prices and cancellation share; a separate classifier estimates future sold-out or blocked-demand signals. |
| Identify opportunities | Evaluates hotels and flight routes by destination, travel date, scarcity, expected return and risk; highlights seasonal patterns and relevant events. |
| Optimize investments | Mixed-integer optimization selects feasible quantities within capital, supplier, city and inventory-type limits. It can recommend spending less than the budget. |
| Maximize profitability | Compares indicative acquisition quotes, feasible lots, buy-now versus wait options and candidate selling prices, accounting for demand response and selling fees. |
| Manage risk | Evaluates 20 modeled scenarios and separate severe stress cases, includes existing unsold inventory, and independently checks constraints before approval. |

## Quick start

### Requirements

- Git and Docker Desktop (Windows/macOS), or Docker Engine with the Compose plugin (Linux).
- Internet access on the first build for container images and dependencies, unless a compatible local wheel cache is available.
- Python 3.12 is needed only for local development, offline evaluation or retraining.

### 1. Clone the repository

```bash
git clone https://github.com/PruthvirajBPatil11/ProcureIQ.git
cd ProcureIQ
```

Already have the latest source? Open a terminal in its root directory (the folder with `docker-compose.yml`).

### 2. Configure the environment

On Windows PowerShell:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

On macOS/Linux:

```bash
test -f .env || cp .env.example .env
```

The default configuration is sufficient for a local demonstration. Edit `.env` privately if you have authorized API credentials.

| Variable | Purpose |
| --- | --- |
| `PROCURE_IQ_PORT` | Local browser port, default `8000`. Set to `8001` if another app uses port 8000. |
| `PREDICTHQ_TOKEN` | Optional. Enables live event collection, subject to provider access, quota and coverage. |
| `GROQ_API_KEY` | Optional. Enables rewriting of verified purchase explanations in simpler language. |
| `GROQ_MODEL` | Model used for optional explanation rewriting (see `.env.example`). |
| `PROCURE_IQ_PLAN_LIMIT` | Requests per 60 seconds per process. Default `0` means no purchase-plan rate limit; other safeguards remain active. |

Never commit `.env`, passwords, live API keys or local ledger databases.

### 3. Run the application

```bash
docker compose up -d --build
docker compose ps
```

Open **[http://localhost:8000](http://localhost:8000)**, or **[http://localhost:8001](http://localhost:8001)** if you configured port 8001.

The API container must be healthy. The `event-worker` container runs separately; the calendar works even when live provider access is unavailable.

### 4. Sign in

```bash
docker compose exec api python -m procure_iq.cli credentials
```

Use the displayed planner username and password in the browser. The first startup creates persistent local credentials; there is no shared default password. Keep these credentials private.

No separate frontend server, model training or historical dataset generation is required for the bundled demonstration.

### 5. Stop or restart

```bash
docker compose down
docker compose up -d
```

Named volumes retain inventory, ledger history and credentials. **Do not use `docker compose down -v` on data-bearing installations.** The Compose project name is fixed; copies of the project may share volumes and should not be started together without deliberate isolation.

## Manager workspace

| Page | Workflow |
| --- | --- |
| **Home** | Set the opening budget on an empty ledger, view remaining cash, invested cost, unsold inventory and upcoming event alerts. |
| **Buying** | Choose next week, next month, next three months or next year; select a destination, budget and risk profile. Generate recommendations, examine the purchase cards, timing, suggested price, and portfolio checks. Approve only if appropriate for the simulation. |
| **Inventory & Pricing** | View open purchases, change an asking price, record simulated sales and fees, and write off expired stock after its service date. |
| **Audit Log** | Review and verify purchase approvals, price changes, sales and expiry actions. |
| **Performance & Insights** | Compare expected and recorded contribution, review expiry and receipts, examine historical validation and next-buy suggestions. |

The Buying page also provides a market map, event-focused planning and historical seasonal route signals. Red route lines represent elevated historical passenger seasonality, not live traffic or confirmed supplier demand.

For a fresh demo ledger, initialize an opening budget of `1000000` (₹10 lakh), then try **Next year → All 15 cities → Balanced**, using a budget within available cash. Actual results vary with date, inventory, provider freshness and the model. A valid no-buy result is part of the workflow.

## How the system works

```mermaid
flowchart TD
    A[Manager: period, destination, INR budget, risk] --> B[Candidate hotels, routes and travel dates]
    C[Archived commercial features and calendar] --> D[History-based demand and price forecasts]
    B --> D
    E[Public market context and optional live events] --> F[Opportunity screening]
    D --> F
    F --> G[Mock supplier quotes, lot sizes, timing and price search]
    G --> H[Budget and portfolio risk optimization]
    I[Existing inventory and cash ledger] --> H
    H --> J[Reviewable purchase recommendation or no-buy]
    J --> K{Manager approves?}
    K -->|Yes, simulation only| L[Inventory and append-only journal]
    K -->|No| M[No stock or money committed]
    L --> N[Performance and next-buy insights]
```

The **history-based ML engine runs automatically** in the manager UI. Earlier simulation and ML engines remain in the technical code for controlled comparisons, not selectable manager options. Fresh, exact-matched provider events may affect favorable modeled scenarios within a bounded sensitivity rule; no-event economics and risk checks must still pass. Groq may simplify explanations but never decides quantities, prices or risk limits.

### Risk policy

| Profile | Modeled new-budget tail-loss limit |
| --- | ---: |
| Conservative | 5% |
| Balanced | 10% |
| Aggressive | 20% |

The 90% conditional value at risk (CVaR) is the average of the two worst nonnegative modeled losses across 20 scenarios. The portfolio also checks existing open lots, concentration, severe adverse demand/price scenarios and the combined planning envelope. These are model assumptions, not guarantees of a maximum actual loss.

## Data and forecasting

| Input | Scope and provenance |
| --- | --- |
| Product catalog | 15 Indian markets, 45 named hotel examples, 34 directed simulated flight products. Names are used for demonstration; properties are not integrated suppliers. |
| Commercial history | 2024-01-01 to 2026-10-31; 572,355 synthetic point-in-time checkpoints and 81,765 service-date outcomes. Includes bookings, searches, look-to-book, blocked requests, sold-outs, cancellations and indicative prices. |
| Calendar and public market context | 2024–2028 festival calendar, sourced tourism guidance and archived airport/route passenger observations. Retrospective passenger indices provide context, not direct point-in-time H2 training features. |
| Live signals | Optional PredictHQ integration; freshness, scope and limitations are labeled. No token or unavailable feed does not prevent calendar-based planning. |
| Model | 22 features; histogram gradient boosting with P10/P50/P90 estimates for demand, retail quote, acquisition quote and cancellation share, plus a stockout classifier. Portable verified numeric inference artifacts are bundled. |

See the [dataset catalog](datasets/README.md) and [advanced forecasting guide](docs/ADVANCED_FORECASTING.md) for source lineage, feature definitions, training, time-aware holdout splits and limitations.

## Evaluation evidence

The archived forecast comparison contains 59,408 matched synthetic holdout decisions. Median remaining-request MAE is **4.07** for History-based ML versus **4.11** for the mature seasonal baseline. This is error in units, not a percentage accuracy claim.

The held-out procurement replay reconciled 144 decisions and 247 settled lots across four independent horizons and four strategies:

| Horizon | Seasonal greedy | Simulator | History-based ML |
| --- | ---: | ---: | ---: |
| Yearly | ₹2,33,074 | ₹78,272 | ₹1,80,419 |
| Quarterly | ₹2,72,727 | ₹1,90,103 | ₹2,66,611 |
| Monthly | ₹1,12,172 | ₹2,71,786 | ₹11,219 |
| Weekly | ₹0 | ₹2,84,306 | ₹0 |

These rounded amounts are synthetic prepaid-channel contribution, not actual profit or evidence of real availability uplift. Buy-none contributed zero in every horizon. The ML policy did not outperform the best comparator in any horizon; weekly ML abstained. Real commercial validation is required before deployment to TBO's purchasing operations.

- [Forecast comparison](docs/evidence/h2_baseline_comparison.json)
- [Historical replay methodology and results](docs/HISTORICAL_REPLAY.md)
- [Operations verification and release gates](docs/PRODUCTION_RUNBOOK.md)

## Technology stack

| Layer | Technology |
| --- | --- |
| Interface | HTML, CSS, JavaScript |
| API and validation | Python 3.12, FastAPI, Uvicorn, Pydantic |
| Forecast training | scikit-learn histogram gradient boosting |
| Runtime forecast and optimization | NumPy, SciPy / HiGHS mixed-integer solver |
| Persistence | SQLite with transactional accounting and journal verification |
| External signals and explanations | PredictHQ and optional Groq |
| Deployment and quality | Docker Compose, pytest, unittest, GitHub Actions |

## Repository structure

```text
ProcureIQ/
├── .github/workflows/      # Automated regression and Docker checks
├── configs/                # Buying policy and live-event configuration
├── datasets/               # Versioned inputs, trained models and validation reference
│   ├── commercial_history/
│   ├── hotel_catalog/
│   ├── india_market_calendar/
│   ├── manager_forecast/
│   └── validation/
├── docs/                   # Architecture, method guides and evidence
│   └── evidence/
├── scripts/                # Data tools, training, replay and smoke tests
├── src/procure_iq/         # Application package
│   ├── agents/live_feed/   # Provider collection and storage
│   ├── api/                # HTTP routes, access and operations
│   ├── manager/            # Forecasts, buying, risk, ledger and insights
│   ├── ui/static/          # Dashboard, map, styles and browser logic
│   └── cli.py              # Local operational commands
├── tests/                  # Unit, integration and UI regression
├── .env.example            # Safe configuration template
├── .gitignore              # Keep private state out of version control
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
├── requirements-runtime-linux.lock
├── CHANGELOG.md
└── README.md
```

See the [complete code map](docs/PROJECT_STRUCTURE.md) for which module to edit for each feature.

## Development and verification

From a fresh Windows PowerShell session:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m pytest -q
python scripts/market_calendar.py verify
python scripts/commercial_history.py verify
python scripts/smoke_http.py
python scripts/verify_replay.py docs/evidence/h6_replay.json
```

The HTTP smoke test uses isolated temporary state without provider credentials. To reproduce the historical evaluation, run `python scripts/replay_procurement.py` then `python scripts/verify_replay.py data/replay/h6-report.json`.

Optional non-Docker local server: `python -m uvicorn procure_iq.api.main:create_app --factory --host 127.0.0.1 --port 8000`. Use `python -m procure_iq.cli credentials` after startup. Local runtime state is written under ignored `data/manager/`; Docker uses named volumes.

For readiness and ledger verification:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/ready
docker compose exec api python -m procure_iq.cli verify
```

Substitute the configured host port. Ready does not establish live-provider freshness or commercial authorization.

### Troubleshooting

| Issue | What to check |
| --- | --- |
| Browser refuses connection | Run `docker compose ps`; check the mapped host port and API health. |
| Port already allocated | Stop the competing app, or change `PROCURE_IQ_PORT` in `.env` and recreate the containers. |
| Dependency download fails | Check Docker Desktop network access and TLS configuration. If you already have a complete Linux Python 3.12 wheelhouse, copy it into `wheelhouse/` at the project root; the Dockerfile can use it. Do not copy a Windows venv or disable TLS verification. |
| Live events unavailable | Inspect the event-worker logs privately. Verify token, provider scope and quota; the bundled calendar remains usable. |
| No recommended purchases | Review the model and risk explanations. No feasible purchase is a valid result, not automatically a software error. |

See [the runbook](docs/PRODUCTION_RUNBOOK.md) for backups, recovery, access controls and troubleshooting.

## Documentation

Start at the [documentation index](docs/README.md) for engineering decisions, detailed algorithms, supplier pricing, risk, validation and operations. See [CHANGELOG.md](CHANGELOG.md) for release history.

## Scope and next steps

ProcureIQ can demonstrate the decision and approval workflow with verified synthetic inputs. It is not an authorized supplier booking system, and its model estimates, event sensitivities and risk limits are not real-market guarantees. A commercial deployment requires authorized TBO booking and search records, real inventory and supplier offer integration, prospective independent performance validation, security and operating reviews, and approved execution controls.
