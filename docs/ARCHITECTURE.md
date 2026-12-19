
# Architecture

## Target data flow (planned)
```mermaid
flowchart TD
    A[Open data / future supplier feeds] --> B[Adapters and schema validation]
    S[Scenario simulator] --> B
    B --> C[Point-in-time features]
    C --> D[Demand / price / cancellation forecasts]
    D --> E[Opportunity ranking]
    E --> F[Scenario-based budget optimizer]
    F --> G[Risk policy and procurement playbook]
    G --> H[Human approval and audit]
    H --> I[API and dashboard]
    J[Live replay] --> B
```

Phase 0 established the typed core. Phase 1 implements local benchmark adapters, validated
synthetic observations, event simulation, integrity manifests and chronological replay preview.
Phase 2 implements an offline historical market adapter and constrained baseline backtest
with separate decision/outcome boundaries and verified accounting reports. Phase 3 implements point-in-time input features, separate labels and purged chronological splits.
Phase 4 implements offline probabilistic forecasts, validation-based model selection, separate
interval calibration and model artifact integrity validation. Phase 5 implements point-in-time,
minimum-lot risk-adjusted opportunity ranking with reason-coded screening gates, independent
snapshot rankings and artifact verification. Phase 6 implements verified single-cutoff scenario
MILP with shared capital and CVaR limits, price ceilings, independent budget sweeps and
exact accounting. Phase 7 verifies the frozen plan, builds a typed procurement draft and publishes
JSON, CSV, PDF and a manifest; verification reconciles JSON/CSV against that original plan.
Phase 8 replays verified held-out snapshots with a fixed-holdings MILP, cash/settlement ledger,
proposed position review alerts and latched simulated risk freeze. Maturity-only outcomes are
separate from allocation inputs. Real inventory feeds, governed approval and production integration remain future.
Phase 9 integrates the local same-origin HTTP application and browser dashboard. It verifies
source artifacts, indexes cutoff-safe opportunities, publishes new simulation plans with
atomic local storage, and serves verified replay journals. Liveness is independent of
artifact readiness; there is no order execution or authenticated multi-user service.

| Layer | Phase 0 | Planned MVP | Possible production evolution |
|---|---|---|---|
| Data | gzip CSV, typed observations, proposed mapping | Parquet/DuckDB | PostgreSQL and object storage |
| Streaming | Offline SQLite-ordered replay preview | Daily verified forecast replay and maturity feed (Phase 8) | Kafka/Flink if throughput warrants |
| Features | Reserved package | Point-in-time functions | Shared feature store |
| ML | Forecast port | Quantile GBM | Tracked artifacts with MLflow |
| Opportunity ranking | Reserved package | Cutoff-safe Decimal scoring | Versioned contract feed and monitored review |
| Optimization | Allocator port | SciPy/HiGHS scenario MILP (Phase 6) | Scaled solver and async workers |
| Playbook | Reserved package | Pydantic and ReportLab verified draft (Phase 7) | Governed approval and audited order workflow |
| Portfolio state | Reserved | Rolling fixed holdings, virtual settlements and risk freeze | Transactional state and access-controlled orders |
| Serving | FastAPI liveness, Docker definition | Versioned API and verified local artifacts (Phase 9) | Authenticated autoscaled service |
| UI | Reserved package | Bundled HTML/CSS/JS dashboard (Phase 9) | Next.js enterprise workspace |
| Observability | Standard logging | Structured metrics | OpenTelemetry / Prometheus / Grafana |

Modular monolith first; do not introduce distributed infrastructure without a measured need.

Phase 10 adds the provenance-separated Event Scout: verified world/catalogue + ranked
snapshot → UTC announcement join → reason-coded event watchlist / matching rows →
semantic verifier → API and dashboard. Optional operator notices enter only this review
layer, never Phase 3–8 forecasts or allocations. Live source authentication remains future.

Phase 10.1 adds a separate operator polling process (PredictHQ/Open-Meteo) →
normalized SQLite snapshots + revision/first-seen ledger → read-only live API/tab.
The live path never feeds historical preprocessing, forecasts, ranking or MILP.

Opt-in local `serve-live` supervises both the API process and the existing
foreground provider worker, which reads provider credentials directly from the
project .env (process environment takes precedence). The API process is not
given provider secrets by this launcher; ordinary Uvicorn never polls providers.

Phase 11: verified feature/model/ranking artifacts → offline exact grouped
Shapley → verified explanation JSON → read-only API → Opportunities. In parallel,
ranking manifest and selected row → gate/central-case sensitivity explanation;
verified playbook → objective and constraint headroom. The API does not load
pickle, recompute provider signals, or modify procurement decisions.

Phase 12 adds a secured local HTTP role gate, request limits, structured audit,
bounded Prometheus metrics, and dependency/write readiness. Generated role
verifiers are isolated from provider secrets, and the API never executes trades.
Docker uses nonroot/read-only inputs and distinct writable draft volume.
SQLite engine backup plus digest audit provides a recovery path.
