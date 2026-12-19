
# ProcureIQ
Risk-aware travel inventory planning for TBO hackathon PS2.

**Status: Phase 0 only.** This repository defines the engineering foundation, not a working
forecaster or procurement optimizer. No forecasts or allocation results are claimed.

## Quick start
Requires Python 3.12 and, for Make targets, GNU Make. No external datasets are required yet.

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

## Health endpoint
```bash
python -m uvicorn procure_iq.api.main:app --port 8000
# in another terminal:
curl http://127.0.0.1:8000/health
```
The response reports process liveness, with `planner_available: false`.

Docker (requires Docker Engine and Compose):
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
