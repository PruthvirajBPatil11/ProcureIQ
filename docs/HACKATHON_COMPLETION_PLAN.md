# ProcureIQ — TBO challenge completion plan

## Agreed scope

- Keep the clean five-page workspace, INR, 15 markets, 45 named hotels, existing simulator and ML demo, Docker workflow, optional Groq editor and manager confirmation.
- No real TBO commercial booking history or authorized supplier API has been supplied. Use visibly synthetic commercial outcomes, archived public seasonality/calendar context, and a mock supplier provider with a replaceable authenticated adapter boundary. Do not execute real purchases, reservations or automatic price changes.
- Both product-level checkpoint history and individual synthetic search/booking/cancellation events. Both purchase timing/quantity and selling price recommendations.
- Architecture and controls can be production-oriented; commercial quality and supplier execution are unvalidated until lawful data, contracted supplier APIs and prospective testing are available. No promised perfect accuracy/profit.

## Delivery stages and measurable acceptance

| Stage | Work | Acceptance gate |
|---|---|---|
| **H1 — Commercial data foundation** | Daily service-date inventory/quotes for selected properties/routes, observation timestamps and lead checkpoints; searches, successful/blocked booking intent, cancellations, capacity, prices and sources; linked event export; schema + verification. | All 15 cities/45 hotels and route set; every row reconciles inventory and funnel counts, quote units bounded by shared capacity, outcomes stored separately; chronological splits and labeled synthetic assumptions; manifests detect tampering; event counts and booking links reconcile. |
| **H2 — Point-in-time feature engineering and probabilistic ML** | Use H1 snapshots, booking pace, search pace, look-to-book, blocked requests, occupancy/sold-out state, historical prices/cancellations, lead and calendar features, with passenger indices kept as sourced context unless historically available (the archive was compiled in Dec 2026). Train separate supervised demand, quote/price, cancellation and sold-out models; keep original simulator. | No later checkpoints/outcomes in features; split/purge using decision and label-availability times; compare against seasonal and current simulation baselines on independent synthetic holdout; report MAE/pinball, coverage, classification PR-AUC/calibration; inspect per type/horizon. No real commercial claim. |
| **H3 — Opportunity and live-market intelligence** | Rank product/date opportunities by expected contribution, supply scarcity, uncertainty and supplier quote availability; link festival and seasonal explanation; live events drive bounded, explicitly provisional adjustments (dedupe, freshness and overlap rules). | Historical sold-out/rejected demand enters screening; live event cannot silently create unlimited uplift, stale signal/unknown dates fail closed; no-event versus event counterfactual and audit; actionable alert and evidence. |
| **H4 — Timing, quantity, supplier and price** | Mock supplier quote adapter and explicit real API contract; compare buy now vs wait for all horizons, quote expiry/version, feasible minimum lots and quantities; test candidate selling prices using bounded synthetic price-response assumption, fees, demand, cancellations and markdown/unsold costs. | Product/date/supplier choice, buy-by window, quote ceiling, lot count and recommended INR resale price, with explicit price-response assumption; no overlapping stock double count; no real booking or auto repricing; stale quote cannot be approved. |
| **H5 — Portfolio and existing inventory risk** | Include currently committed lots, unspent budget, correlated downside scenarios, exposure caps, expiry/markdown, unsold losses and risk-adjusted incremental contribution. | Budget and capital reconcile; risk caps enforced for both current holdings and incremental plan, including adverse stress, no forced purchase; integer lots and exact post-solve audit; stale/duplicate approval blocked. |
| **H6 — Honest replay and business validation** | Time-ordered replay with no future features, inventory accounting and settlement; compare buy-none, fixed seasonal/greedy, current simulator, and enhanced ML policy on the same held-out synthetic market outcomes; availability and profit/risk measures. | Report fill/availability, stockouts, unsold/expired units, utilization, total incremental contribution and downside; compare paired outcomes and show failures, no aggregate double-count of snapshots; test stress and drift; commercial signoff remains blocked. |
| **H7 — Manager workflow and production verification** | Fit outputs into existing Buying, Home, Inventory, Audit and Performance pages; no new clutter; reason from verified inputs; audit/version, access controls, CI, Docker one-command startup, backups, logging and smoke checks. | End-to-end manager workflow across 4 horizons, both engines and mock quotes; verify contracts and safety after restart, invalid data/quote rejection, CI and container smoke evidence; operational limitations and final engineering report/demo guide. |

## Challenge objective traceability

- Predict demand: H1/H2/H3.
- Identify opportunities: H2/H3/H4.
- Allocate investment: current optimizer plus H4/H5.
- Maximize profitability: H4/H5/H6.
- Manage risk and availability: H2/H3/H5/H6.
- Manager decision-support platform: H7.

Each stage is a merge-only patch and independent tests. Later stages consume artifacts from the previous stage rather than removing earlier features. Real integration, real booking data and measured commercial performance are external dependencies; mock-ready is not live production.

**Current release:** H7, manager-first local decision-support pilot with H1–H6/H6.1, three forecast modes, verified mock strategy/portfolio, historic validation reference, authenticated operations metrics, verified backup/restore drill and isolated source/HTTP acceptance. See PRODUCTION_RUNBOOK.md. CI configured; H7 Docker Desktop and visual browser verification pending on user machine. Commercial data, measured incremental available inventory/profit, actual supplier integration and prospective validation remain external release gates.
