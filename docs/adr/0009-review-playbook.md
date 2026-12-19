# ADR 0009 — Generate a verified, approval-only playbook
Status: accepted in Phase 7.

## Decision
Use a typed Pydantic document as the canonical draft, with CSV for position review and
ReportLab for compact local PDF generation. Consume the verified frozen Phase 6 plan,
not a new solve or new predictions. Record review settings, source lineage, expected
economics, proposed timing and triggers, explicit uncertainty and approval requirements.
Separate unconfirmed alternative contract inquiries from selected allocations.
Use staged publication and hashes, and regenerate the JSON/CSV during verification.

## Alternatives
A dashboard-only view would not provide a portable review document or a stable input
for subsequent replay. A free-form LLM-generated memo could alter financial quantities
or omit qualifications; deterministic templates are more suitable for these structured
calculations. Actual order and exit automation is out of scope until replay and
approval controls are implemented.

## Consequences
Reproducible structured recommendations, offline rendering and traceability without
extra services; additional report dependency and template maintenance. Hashes do not
prove authenticity; PDF byte checks are not a semantic proof. Timing, inquiry filters
and sales thresholds are illustrative, configurable and need real contract calibration.
