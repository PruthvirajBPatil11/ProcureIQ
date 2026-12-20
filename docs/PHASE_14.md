# Phase 14 - Final rehearsal and stakeholder handoff

This is the final planned documentation and rehearsal increment. Runtime code,
datasets, models, configurations and generated plan artifacts are unchanged.
Phase 12 is still the runtime release; Phases 13 and 14 add documentation and
verification evidence. No retraining, transaction or supplier order occurs.

## Deliverables

- [Demo and viva guide](ProcureIQ_Demo_and_Viva_Guide.pdf) — role-by-role script,
  preflight, click path, Q&A and discussion checklist.
- [Editable demo script](MENTOR_DEMO_GUIDE.md) and
  [mentor feedback record](MENTOR_FEEDBACK_TEMPLATE.md).
- [Engineering report](ProcureIQ_Final_Engineering_Report.pdf) and
  [Windows setup guide](ProcureIQ_Setup_Guide.pdf) remain included.

## Completion boundary

The planned engineering workflow and the rehearsal preparation are complete.
A live mentor meeting and mentor acceptance have not been performed. The
meeting record is blank intentionally. Commercial launch still requires the
real-data, validation, provider-license, identity, infrastructure, security
and operational evidence gates in OPERATIONS_RUNBOOK.md.

## Local verification

- 275 unittest methods passed; zero failures or errors. Includes secured
  planner draft creation, viewer denial and audit redaction.
- Actual saved-artifact API smoke returned a newly generated $5,000 draft
  (six positions, $4,990.98 used, $9.02 unspent), forecast/explanation,
  reconciled stress replay, historical event and stored live signals.
- Node DOM-double logic harness passed all five checks. It exercises the
  real JS with actual captured API responses, but it does not render CSS
  or run in a real browser. Chromium's launcher existed but the browser
  executable was missing in this environment. Manual browser checking
  on the demonstration laptop remains necessary.
- No provider requests, real trades or forecast modifications occurred.
  The local smoke returned seven stored demo-weather observations and a
  skipped PredictHQ batch; the earlier user Windows receipt is distinct.

Receipts: evidence/phase_14_tests.txt, phase_14_ui_logic.txt and
phase_14_rehearsal.json. Reproduce the developer smoke from the project root
with the existing full artifacts and installed Node.js:

```powershell
python scripts/capture_dashboard_smoke.py --out data/processed/dashboard/rehearsal-new.json
node scripts/smoke_dashboard.mjs data/processed/dashboard/rehearsal-new.json
```

Choose an unused output path. This isolated harness is not an alternative
to authenticated server acceptance and real browser tests.
