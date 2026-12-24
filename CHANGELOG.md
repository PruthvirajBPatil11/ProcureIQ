# Changelog

The current manager-focused application is a standalone replacement for the earlier USD artifact-driven prototype. This history records the evolution of the manager product; it is not a list of installation steps. New installations should follow [README.md](README.md).

## H7.4 — Market map

- Updated the India boundary rendering and retained 15 city markers, route links and event indicators.
- Added offline boundary and coordinate regression checks.

## H7.3 — Simplified Buying workflow

- Made History-based ML the default and only manager-facing demand engine.
- Enabled mock supplier quote, timing and pricing evaluation and bounded event sensitivity automatically.
- Kept earlier engines available to technical evaluation and preserved no-buy, explicit review and approval behavior.

## H7.2 — Purchase cards

- Replaced the wide recommendation table with readable purchase cards, visual hierarchy and expandable explanations.
- Added UI regression coverage.

## H7.1 — Local plan request policy

- Defaulted local purchase-plan request limit to unlimited, with a configurable per-minute limit.
- Retained authentication-failure and concurrency safeguards.

## H7 — Operations and local pilot verification

- Added operational status, protected process metrics, verified SQLite ledger snapshots, recovery verification and bounded container logging.
- Expanded cross-platform regression checks, Docker startup/restart checks and displayed historical evidence.
- See [production runbook](docs/PRODUCTION_RUNBOOK.md).

## H6 / H6.1 — Historical evaluation and archive portability

- Compared four procurement strategies over four independent planning horizons on synthetic held-out outcomes.
- Added a strictly verified portable-content fallback for equivalent compressed archives, including Windows line-ending differences.
- See [historical replay](docs/HISTORICAL_REPLAY.md).

## H5 — Whole-portfolio risk

- Included existing unsold holdings in combined capital exposure, CVaR and severe-stress checks.
- Added independent approval-time portfolio revalidation.
- See [portfolio risk](docs/PORTFOLIO_RISK.md).

## H4 — Supplier offers, purchase timing and selling prices

- Added mock quote adapter, feasible lot sizes, quote expiry, price ceilings, buy-now versus wait evaluation and candidate selling prices.
- See [supplier timing and pricing](docs/SUPPLIER_TIMING_PRICING.md).

## H3 — Opportunity intelligence

- Added ranking based on economic potential, downside, historical scarcity and indicative availability.
- Added bounded, date-matched live-event sensitivity with an unchanged no-event eligibility gate.
- See [opportunity intelligence](docs/OPPORTUNITY_INTELLIGENCE.md).

## H2 — Probabilistic demand forecasting

- Added the history-based gradient-boosting engine with four sets of quantile predictions and a stockout classifier.
- Added time-aware holdout metrics and portable numeric inference artifacts.
- See [advanced forecasting](docs/ADVANCED_FORECASTING.md).

## H1 — Commercial history

- Added a reproducible, labeled synthetic archive of bookings, searches, cancellations, sold-outs, prices and mock supplier quotes.
- See [commercial history](docs/COMMERCIAL_HISTORY.md).

## Initial manager workspace

- Introduced five manager pages, INR accounting, a public market calendar, a preselected 45-hotel catalog, 34 simulated flight products and configurable live events.
- Added original simulation, initial ML, optional Groq explanation rewriting and the SQLite journal.
- See [engineering](docs/ENGINEERING.md), [initial ML](docs/ML_FORECASTING.md) and [named hotels and Groq](docs/NAMED_HOTELS_AND_GROQ.md).

Commercial validation, supplier execution and enterprise release approval remain outside the current pilot.
