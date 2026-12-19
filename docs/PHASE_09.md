# Phase 9 — Backend API and interactive dashboard

## Purpose
Phases 0–8 already built the decision engine. Phase 9 gives procurement analysts a
single application to explore historical opportunities, change budgets/risk policies,
generate a review-only plan and inspect the chronological risk behavior without
having to run every CLI command. The data is still synthetic, not TBO transactions.

## Implementation
- FastAPI and Pydantic: contract validation, OpenAPI, predictable HTTP errors and
  a separate process liveness / artifact readiness distinction.
- Bundled HTML, CSS and vanilla JavaScript: four responsive views, same origin,
  no frontend build tool, remote library or online font requirement.
- Python artifact service: reuse existing Phase 5, 6, 7 and 8 verifiers; index
  cutoff-specific rows once; only show the chosen product/service-date history
  through the selected observation; invalidate cached verification when file
  metadata changes. No outcomes enter the plan-generation inputs.
- Phase 6 SciPy/HiGHS MILP and Phase 7 ReportLab: recompute a budget's actual
  allocation and publish the already-defined review-only playbook, including PDF.
  Atomic publication with UUID run ID, persisted on disk across server restarts.
- Phase 8: read the previously generated four replay journals, reconstruct their
  accounting and decisions before displaying them. Never confuse historical
  realized proxy P&L with forward-looking plan estimates.
- Basic local safety: loopback binding, trusted Host, same-origin POST, body
  restriction, bounded input, fixed paths and content/security headers. No
  execution endpoint and no public deployment.

## Interface
| View | Actions |
|---|---|
| Planner | Change budget, risk profile and available date; create a real plan, inspect positions, risk and capital, review hotel inquiries, load a saved run, download PDF |
| Opportunities | Filter by cutoff, product, city and qualification; paginate; inspect forecast quantiles and observation history |
| Market Replay | Select verified historical scenario, step or play timeline, inspect committed capital, P&L, modeled risk, freeze and settlement events |
| Data & Evidence | Verify ranking readiness, view source ID and artifact presence, navigate API/schema and health |

Risk profiles remain Phase 0 policy examples (conservative 5%, balanced 10%,
aggressive 20% modeled stop-loss target; check active YAML for exact values).
They are not empirical safety guarantees. Recorded ranking profile is displayed
separately from the policy applied by the real new portfolio optimization.

## Why these specific boundaries?
- Budget 1–10,000,000 with at most two decimal places: deliberately bounded local
  simulation and USD precision, not a supplier minimum or maximum.
- Cutoff must exist in held-out ranking: avoids invented future forecasts.
- Page size 1–100, default 15: bounded responses and manageable rendering.
- 4 KiB JSON body, one simultaneous solve and 20 persisted run directories:
  operational guardrails for a single laptop, not capacity claims. A full store
  requires manual archive while the service is stopped. No silent eviction.
- Verify then cache file signatures: avoids repeatedly parsing the large ranking
  or replay, yet rechecks normal local modifications. Not a signature/trust system.
- Modular monolith: reuses one tested decision core, reduces deployment complexity;
  frontend/server separation or workers should be driven by measured needs.

## Measured result
A full-data local API run verified 44,226 ranking candidates at 87 cutoffs. POST
with $5,000, balanced and 2026-09-20 created a new plan (201), using $4,990.98
across six selected positions; expected incremental contribution $4,617.392.
The PDF downloaded as PDF and the run was verified again after API restart.
The test run was removed after verification; users generate their own run IDs.

All four saved replay variants returned a semantically reconciled 90-day journal.
Severe stress froze new commitments on 2026-09-21, ending with incremental loss
$4,324.42 in this local synthetic run. A stop-loss target is not a maximum loss.
Local user's Windows Phase 8 showed slightly different proxy economics; see ledger.

## Run from PowerShell
Keep existing data, virtual environment and Git metadata when merging the release.

```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq validate-config
python -m uvicorn procure_iq.api.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000; use http://127.0.0.1:8000/docs for API documentation.
In a separate PowerShell:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/api/v1/status
```

Do not regenerate existing artifacts into the same output location. If ranking or
replay data is missing, follow the prior phase commands in README and PHASE_08.md.
The default playbook is read from its Phase 7 location. New generated plan
directories are in data/processed/dashboard/runs by default and git-ignored.

## Evidence and remaining work
198 local unittest methods passed. Socket-serving smoke, package wheel assets,
API validation, source tamper rejection, restart persistence, real optimizer calls,
PDF output and all four replay reconstructions checked. JS syntax check and
DOM-logic interaction smoke passed with actual API payloads. Optional reproduction
(only if Node is installed and required Phase 5/7/8 inputs exist):

```powershell
python scripts/capture_dashboard_smoke.py --out data/processed/dashboard/smoke-fixture.json
node scripts/smoke_dashboard.mjs data/processed/dashboard/smoke-fixture.json
```

The optional fixture output must not already exist. The harness is not an actual
browser; visual verification on Windows remains needed because the local Chromium
executable was missing. Docker runtime, Ruff, hosted CI, public deployment and
Phase 9 Windows pytest not verified here. Cold replay verification took 11–25 s
in a single local sample. No authentication, database, multi-tenant isolation, live
supplier connection, real orders or production approval. Phase 10 adds event
intelligence, not a claim that an external system already exists.
