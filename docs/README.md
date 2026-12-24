# Engineering documentation

Use this index to find the relevant document without reading the entire development history.

## Getting started

- [Project overview and setup](../README.md)
- [Code structure and ownership](PROJECT_STRUCTURE.md)
- [Release history](../CHANGELOG.md)
- [Final engineering report](ProcureIQ_Final_Engineering_Report.pdf)

## Data and modeling

| Guide | Contents |
| --- | --- |
| [Dataset catalog](../datasets/README.md) | Versioned inputs, provenance, files and model artifacts |
| [Commercial history](COMMERCIAL_HISTORY.md) | Synthetic generation, data contracts and verification |
| [Initial ML](ML_FORECASTING.md) | Earlier forecast engine retained for comparative evaluation |
| [Advanced forecasting](ADVANCED_FORECASTING.md) | Current demand model, 22 features, time-aware splits and evaluation |
| [Named hotels and Groq](NAMED_HOTELS_AND_GROQ.md) | Property examples and optional plain-language explanations |

## Procurement methods

| Guide | Contents |
| --- | --- |
| [Opportunity intelligence](OPPORTUNITY_INTELLIGENCE.md) | Scarcity, ranking, economic screening and event sensitivity |
| [Supplier timing and pricing](SUPPLIER_TIMING_PRICING.md) | Mock offers, lot sizing, timing, pricing and acquisition ceilings |
| [Portfolio risk](PORTFOLIO_RISK.md) | CVaR, stress, concentration and existing inventory |
| [Historical replay](HISTORICAL_REPLAY.md) | Held-out strategy comparison, settlements, evidence and limitations |

## Deployment and operations

- [Production-oriented pilot runbook](PRODUCTION_RUNBOOK.md): readiness, local access, backup, recovery, monitoring and commercial release gates.
- [Migration](MIGRATION.md): verified transfer of an existing INR manager ledger; do not import legacy USD artifacts.
- [Engineering overview](ENGINEERING.md): initial manager architecture and decisions.
- [Hackathon completion plan](HACKATHON_COMPLETION_PLAN.md): historical development roadmap.

## Archived evidence

The [evidence directory](evidence/) contains saved results and fixture receipts, not live system state. Useful starting points:

- [Commercial archive verification](evidence/h1_commercial_verified.json)
- [Forecast baseline comparison](evidence/h2_baseline_comparison.json)
- [Opportunity fixture](evidence/h3_fixture.json)
- [Supplier/timing/pricing fixture](evidence/h4_fixture.json)
- [Portfolio risk fixture](evidence/h5_fixture.json)
- [Held-out strategy replay](evidence/h6_replay.json)
- [Replay reconciliation](evidence/h6_reconciliation.txt)
- [HTTP smoke evidence](evidence/h7_http_smoke.json)

Some detailed guides describe earlier release behavior. The root README and current implementation are the reference for today’s manager interface. Historical results must not be presented as current commercial performance.
