# Phase 13 - Engineering report and delivery

The documentation-only release summarizes the implemented Phase 12 application.
Read [the final engineering report](ProcureIQ_Final_Engineering_Report.pdf).
The PDF explains the problem, how to use the software, input provenance, every
engineering phase, mathematical and configurable decisions, evidence, and next
steps. The [Windows setup guide](ProcureIQ_Setup_Guide.pdf) contains the complete first-run commands.
The runbook and individual phase specifications remain authoritative
for operational commands and low-level contracts. The Phase 12 user-reported
Windows benchmark and provider receipts are recorded in
`evidence/phase_12_windows_reported.json` without secrets or raw provider data.

No model retraining, solver change, API change, dataset replacement, or deployment
is performed in Phase 13. Runtime configuration/version remains Phase 12; this
is intentional. Data and credentials stay untracked. The evidence distinguishes
synthetic proxy results, externally fetched advisory weather/events, and future
commercial validation. Phase 14 is presentation rehearsal and stakeholder review.

## Read and share

1. Read the report's first two pages for the business story and scope.
2. Split team study: one person covers the data, features and models; another
   covers screening, optimization, risk and operations. Both should understand
   the complete workflow and the limitations.
3. Run the Windows demo using `README.md`, `DEMO_SCRIPT.md` and
   `OPERATIONS_RUNBOOK.md`. Preserve generated artifacts and local credentials.
4. Discuss required supplier data, contract economics, commercial provider rights,
   deployment and acceptance criteria before any commercial pilot.

## Verification

The engineering report is a standalone, rendered, page-numbered PDF, not a new
execution of the pipeline. Measured metrics come from the archived evidence,
plus the user's clearly labeled receipts. The full 24-page A4 layout is rendered, text-extracted and visually checked.
Build source: scripts/build_engineering_report.py; default output is the report
under docs. The documentation snapshot retains the measured values, not a live
re-evaluation of the pipeline.
