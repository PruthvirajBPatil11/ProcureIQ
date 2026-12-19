# Phase 0 — Engineering foundation

## Implemented
- Source-layout Python package, module boundaries and placeholders for Phases 1–14.
- Typed YAML configuration with explicit validation, named risk profiles and SHA-256 fingerprint.
- Domain models for hotel/flight products, opportunities, scenario, position and initial playbook.
- Explicit registries and Protocol interfaces for data sources, forecasters and allocators.
- CLI for configuration validation; process liveness endpoint.
- Docker/Compose definitions and GitHub Actions workflow; neither executed in this environment.

## Decisions and reasons
- Modular monolith avoids unnecessary distributed infrastructure in a small MVP.
- Decimal at monetary interfaces; define optimizer units and conversion/rounding later.
- Invalid configuration, duplicate registrations and invalid playbook capital fail explicitly.
- FastAPI liveness deliberately does not imply model/planner readiness.
- No external data or API calls in Phase 0. TBO field mappings are proposals.

## Evidence (locally executed)
- `make check`: 25 tests passed and source compilation succeeded.
- Live localhost HTTP check: 200; phase=0, planner_available=false.
- Configuration validation: default and conservative policy snapshots saved.
- Editable package built and installed offline into a virtual environment using already installed dependencies; console entrypoint validated.
- See `docs/evidence/` for raw execution and runtime versions.

## Open items / constraints
- Docker executable, pytest and Ruff were not installed; unittest suite and live API tested instead.
  Hosted CI and container builds are unverified. Dependency lockfile and security review are pending.
- Business defaults (USD, risk preferences, minimum lots, planning horizon, capital cost) are
  provisional; obtain organizer approval. A configured target isn't a predicted or guaranteed risk.
- Numeric business golden tests from the brief belong with the feature/forecast/optimization
  implementations, not empty Phase 0 placeholders.
- No ML, simulation, data, optimization, authentication or production deployment is implemented.

## Next phase
Data adapters and travel-market digital twin. Verify licenses before acquiring external datasets,
implement canonical schema checks and reproducible event simulation, then document and test each.
