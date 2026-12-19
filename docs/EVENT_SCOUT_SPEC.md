# Event Scout contract and verification

Source world-v1 must be synthetic_not_tbo and same dataset_id/currency as the
verified ranking-v1 held-out cohort. World verifier hashes all six source files;
only catalogue/events/ranking rows are parsed by Phase 10. Neither labels,
oracle outcomes nor training model serialization is interpreted. World event
timestamps are UTC and unique IDs required. Input ranking rows must use UTC
midnight and correct positive lead; original event counts are reproduced exactly.

A snapshot is defined at an actual ranking cutoff T, H=T+lookahead_days.
Visible synthetic event if known_at <= T. Visible operator notice if
published_at <= first_seen_at <= T. Only display if starts <= H and ends >= T.
A matching ranking row has city equal and service_date in
[max(T, starts), min(H, ends)]; matches do not imply causation.
An event can have zero matched rows because checkpoint/route coverage differs.
Review priority from settings is not a decision score; no forecast adjustment.
External records are never assigned multipliers, probabilities or confidence.
Synthetic IDs and notice IDs are namespaced. Different sources may refer to
the same event; no fuzzy dedup or corroboration claim. Distinct row-ID unions
prevent double counting overlap. Preview ordered existing rank then row ID;
screened-out rows follow qualified rows.

Artifacts:
- watchlist.json: date-keyed snapshots with signal records and counts.
- notices.json: sorted normalized input as supplied by operator (empty default).
- scout_manifest.json: schema version, selected settings, source IDs, verified
  summary, byte sizes/checksums, canonical scout_id. No authority to execute.

CLI verification reconstructs every snapshot and metadata and compares both
to saved payload; no solver, external web fetch, or label loading. Hash and
reconstruction are integrity evidence within a trusted workspace, not a signature
or proof that operator notice claims are true. Source file data and metadata
must be unchanged while generating/verifying.

HTTP GET /api/v1/events?as_of=YYYY-MM-DD returns a typed single-cutoff snapshot
only, with source IDs, event details, preview and union counts. 404 if missing
or unknown cutoff; 409 on failed integrity/reconciliation; 422 invalid date.
The API never accepts arbitrary URLs or file paths. Status event_scout_present
means file presence, not source verification until access. Successful checks
cached by stat signature along with source paths. All records stored locally.
