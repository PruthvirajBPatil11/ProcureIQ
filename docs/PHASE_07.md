# Phase 7 — verified procurement playbook

## Purpose
Phase 6 chooses *what quantity to allocate*. Phase 7 shows a procurement reviewer *what
the proposal means, why it was selected, what to reconfirm, and when to investigate exit
options*. It preserves the optimizer result and adds a typed, exportable, auditable approval
draft. The application does not authorize execution.

## Implementation
- Pydantic schema and configurable YAML review policy with bounded validated values.
- Decimal amounts, deterministic ordering and exact budget selection from the frozen plan.
- ReportLab PDF with position details, approval gates, alternatives, review timing, risk,
  source traceability and assumptions; accompanying JSON and CSV.
- Staged publication, SHA-256 manifests and deep semantic source reconciliation.
- CLI commands generate-playbook and verify-playbook. Existing APIs remain liveness only.

## Local validation
172 unittest methods passed, including 18 new Phase 7 test methods. Three golden policy
subcases remain. Three real synthetic plan exports verified against the exact source;
generated PDFs opened, rendered and inspected for pagination, margins and readability.

| Example | Budget USD | Positions | Capital USD | Mean modeled incremental contribution USD | Modeled CVaR limit USD | Inquiries | PDF pages |
|---|---:|---:|---:|---:|---:|---:|---:|
| Balanced | 1,000,000 | 10 flights | 22,373.00 | 19,261.344 | 100,000 | 5 | 13 |
| Balanced sweep | 5,000 | 5 flights, 1 hotel | 4,990.98 | 4,617.392 | 500 | 5 | 9 |
| Conservative | 1,000,000 | 10 flights | 22,373.00 | 19,261.344 | 50,000 | 5 | 13 |

All are one historical synthetic cutoff, 2026-09-20 00:00 UTC. Modeled CVaR is zero
in these regimes; this is not a guarantee of zero loss. Default allocation uses 260
flight seats and does not exhaust the budget. Mixed plan demonstrates that hotel pre-buy
and hotel contract inquiries are distinct. The risk cap is a limit, not a prediction.
The source plans and output IDs are local and may differ from Windows builds. Dates
are historical; proposed reviews are not current trade recommendations.
See evidence/phase_07_* for generation, verification, tests and compact output evidence.

## Run on Windows
Preserve Phase 6 generated data and the virtual environment.
```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq generate-playbook
procure-iq verify-playbook data/processed/playbooks/playbook-v1
Invoke-Item data/processed/playbooks/playbook-v1/playbook.pdf
procure-iq generate-playbook --plan data/processed/plans/sweep-low-v1 --budget 5000 --out data/processed/playbooks/playbook-mixed-v1
procure-iq verify-playbook data/processed/playbooks/playbook-mixed-v1 --plan data/processed/plans/sweep-low-v1
Invoke-Item data/processed/playbooks/playbook-mixed-v1/playbook.pdf
```
If a destination exists use a new --out. For a conservative report specify the saved
plan-conservative-v1 as --plan and a different --out. Do not commit generated market, model,
plan or playbook artifacts. See PLAYBOOK_SPEC.md for parameter rationale and boundaries.

## Remaining
Live chronological replay, held-position state, monitored stop-loss/exit actions, serving,
authentication, event ingestion, explainability and production hardening. Real supplier
terms, monitored controls and validation require actual data and governed authorization.
