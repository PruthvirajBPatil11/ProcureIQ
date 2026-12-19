# Engineering and production-readiness report ledger

This living record feeds the final PDF. Do not upgrade a claim without linked evidence.

| Phase | Implementation evidence | Production-readiness contribution |
|---|---|---|
| 0 | PHASE_00.md, ADRs, evidence/phase_00_* | Typed interfaces, configuration validation, CI/container definitions and liveness checks |
| 1 | PHASE_01.md, PHASE_01_DATA_CONTRACT.md, ADR 0003, evidence/phase_01_* | Validated synthetic data, reproducible ingestion, point-in-time events, integrity evidence |
| 2 | PHASE_02.md, BACKTEST_SPEC.md, ADR 0004, evidence/phase_02_* | Reproducible chronological policy comparison; explicit synthetic financial accounting and report integrity |
| 3–14 | Pending | Pending |

Final report sections: executive summary; problem analysis; solution and architecture; technologies
and alternatives; data engineering; ML experiments; mathematical optimization; risk management;
interface and API; access control/audit; deployment and operations; measured tests and backtests;
limitations and business validation; conclusion.

For each phase record implementation, tooling, rationale, alternatives, actual tests, limitations,
and artifact paths. Include measured results only. Mark proposed production systems as planned.

## Phase 0 cross-platform evidence (user-reported)
Windows Python 3.12.8: pytest 25 passed, 3 subtests passed (1.49s); configuration valid and
Uvicorn application startup complete. User's Git log reported successful push of 145 files,
commit 6ff7cdc, main -> origin/main. These are user-provided terminal results, not current
hosted CI observations.

## Phase 1 evidence
See PHASE_01.md, PHASE_01_DATA_CONTRACT.md, DATA_SOURCES.md, ADR 0003, and evidence/phase_01_*.
The software now has a deterministic market generator, integrity manifest, local benchmark
adapters and chronological observable replay. External raw datasets remain pending.

## Phase 1 Windows validation (user-reported)
47 tests and 3 subtests passed (5.21 s); seven-day and 730-day worlds generated, six files verified
for each; five-event replay preview worked. Full counts matched local results exactly:
5,334,246 accepted booked units, 532,197 cancelled, 4,802,049 final confirmed; 551,880 market
observations; 1,373,235 event cohorts; 99,354 oracle rejected; 24,041 sell-out checkpoints.
Windows dataset ID aadc259b152c7b3a939f71085c943d1b9f9d6c0ea40d39d52467ba55d6a75dcb differs
from local dataset ID; aggregate reproduction demonstrated, not byte-level cross-platform identity.

## Phase 2 evidence
See PHASE_02.md, BACKTEST_SPEC.md, ADR 0004 and evidence/phase_02_*.
Four deployable-in-simulation comparison policies and an evaluation-only hindsight comparator;
365-day synthetic evaluation, 45,990 candidates, all 67 local unittest methods passed, 3/3
report files verified. No genuine strategy optimization yet.
