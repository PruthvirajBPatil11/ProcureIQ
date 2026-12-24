# Project structure

ProcureIQ uses a small Python application package with explicit modules for the business workflow. The UI, HTTP API, data artifacts, operations and validation remain separate. This avoids mixing frontend presentation, forecasting, supplier logic and accounting into one file.

## Top-level directories

| Path | Responsibility |
| --- | --- |
| [`configs/`](../configs/) | Versioned risk/buying policies and event-provider configuration |
| [`datasets/`](../datasets/) | Versioned model artifacts, public context, synthetic history and reference evidence |
| [`docs/`](./) | Technical documentation and archived experiment receipts |
| [`scripts/`](../scripts/) | Explicit offline generation, training, replay and verification commands |
| [`src/procure_iq/`](../src/procure_iq/) | Runnable application package |
| [`tests/`](../tests/) | Unit, integration and browser-logic regression checks |
| [`.github/workflows/`](../.github/workflows/) | CI checks on Linux and Windows |
| `data/` | Generated local state, backups and replay reports (not committed) |
| `.env` | Private machine-specific configuration (not committed) |

The application uses integer paise for accounting. Datasets and model manifests are hash-verified; do not change names, line endings, or file content casually.

## Application code map

### HTTP and operations

| Module | Responsibility |
| --- | --- |
| [`api/main.py`](../src/procure_iq/api/main.py) | FastAPI app creation, static UI, health/readiness and route registration |
| [`api/access.py`](../src/procure_iq/api/access.py) | Local authentication, roles, request controls and credentials |
| [`api/operations.py`](../src/procure_iq/api/operations.py) | Operational status and process metrics |
| [`cli.py`](../src/procure_iq/cli.py) | Credentials, ledger verification, snapshot/import, event worker commands |

### Manager domain

All files in this table live in [`src/procure_iq/manager/`](../src/procure_iq/manager/).

| Area | Files | Responsibility |
| --- | --- | --- |
| Forecasting | `advanced_forecast.py`, `forecast.py` | H2 history-based inference and earlier forecast engine |
| Historical inputs | `commercial_history.py`, `history_arrays.py`, `history_binding.py` | Synthetic history, array representation and verified archive/model binding |
| Market context | `calendar.py`, `market.py`, `hotels.py` | City, seasonal, calendar, route and hotel context |
| Opportunities | `opportunities.py` | Product/date screening, scarcity, ranking and event sensitivity |
| Supplier and pricing | `suppliers.py`, `purchase_strategy.py` | Mock quotes, quantity feasibility, timing, price selection and ceiling |
| Portfolio planning | `buying.py`, `portfolio.py` | Request planning, candidate selection, budget/lot optimization, scenario and whole-portfolio risk |
| Manager HTTP routes | `routes.py` | Inputs, plans, approvals, inventory, audit and performance endpoints |
| Explanations | `explanations.py` | Verified reason text and optional LLM rewrite |
| Accounting | `ledger.py`, `backups.py` | Persistent inventory, cash, settlement, journal, verified backups |
| Insights and evaluation | `performance.py`, `validation.py`, `replay.py` | Recorded outcomes, feedback, shipped validation reference and offline replay |

### External signals

[`agents/live_feed/`](../src/procure_iq/agents/live_feed/) contains the event contracts, credentials resolver, HTTP client, provider adapters, ingestion and SQLite store. The event worker is a separate service. The manager reads the stored feed rather than making provider calls on every buying request.

### Browser interface

[`ui/static/`](../src/procure_iq/ui/static/) contains four maintained files:

- `manager.html` — five workspace pages and dialogs.
- `manager.css` — responsive layout, visual styles and purchase cards.
- `manager.js` — UI state, API calls, interaction and rendering.
- `india-boundary.js` — localized map geometry.

### Offline scripts

| Purpose | Command from repository root |
| --- | --- |
| Check market/calendar data | `python scripts/market_calendar.py verify` |
| Verify commercial history | `python scripts/commercial_history.py verify` |
| Compare forecasting baselines | `python scripts/evaluate_advanced_baselines.py` |
| Train earlier and history-based forecast artifacts | See `scripts/train_manager_forecast.py`, `scripts/train_advanced_forecast.py` and [forecast guide](ADVANCED_FORECASTING.md). Training is optional. |
| Evaluate the H3–H5 fixtures | `evaluate_h3_fixture.py`, `evaluate_h4_fixture.py`, `evaluate_h5_fixture.py` |
| Generate and reconcile historical replay | `python scripts/replay_procurement.py`, then `python scripts/verify_replay.py data/replay/h6-report.json` |
| Isolated HTTP lifecycle smoke | `python scripts/smoke_http.py` |

Run scripts with Python 3.12 and the project installed in a virtual environment. Do not regenerate validated archives or retrain the checked-in model just to run the application.

## Persistence and deployment

- Docker builds one Python image and runs the API and event worker as separate services.
- `manager-state` stores the SQLite manager ledger and generated access credentials; `events` stores the live provider cache.
- The API reads the provider cache with a read-only mount. The event worker writes it.
- Outside Docker, local state lives in ignored `data/` paths. Backups and exports are private operational artifacts, not source files.
- The `wheelhouse/` directory is an optional local cache for Linux Python 3.12 packages, not a committed dependency folder.

## Change a feature without breaking the workflow

| If you want to change… | Start with… |
| --- | --- |
| Layout or card styling | `ui/static/manager.html`, `manager.css`, `manager.js` |
| Date/city/event context | `manager/calendar.py`, `manager/market.py`, `configs/live_events.yaml` |
| Default buying policy | `configs/manager_buying.json`, `manager/buying.py` |
| Forecast outputs/model | `manager/advanced_forecast.py` and the matching training/evaluation scripts |
| Pricing or supplier behavior | `manager/suppliers.py`, `manager/purchase_strategy.py` |
| Portfolio risk | `manager/portfolio.py` and the buying policy |
| Inventory, receipts, or settlement | `manager/ledger.py`, `manager/performance.py` |
| API security or backup operations | `api/access.py`, `api/operations.py`, `manager/backups.py` |

Keep module and verified artifact paths stable: Docker packaging, runtime imports, manifest validation, tests and existing documentation refer to them. After a code change, run the applicable unit/integration checks and review the full manager workflow.
