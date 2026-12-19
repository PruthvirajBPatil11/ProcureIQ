# Phase 10 — Event intelligence and source-aware watchlists

## Objective
Let an analyst see which announced events overlap the service dates of the
ranked hotel/flight inventory at an available historical decision cutoff.
This is a review aid, not a new prediction model, a live news agent or execution authority.

## Build
1. Read the verified Phase 1 world event catalogue and catalogued cities.
2. Verify Phase 5 held-out ranking and require matching dataset ID/currency/provenance.
3. At each available UTC midnight cutoff, allow only synthetic events with
   known_at <= cutoff, or individually supplied notices with
   published_at <= first_seen_at <= cutoff.
4. Reconcile known_event_count for **every** ranked row with original synthetic
   event city/service-date interval and announcement time, even if screened out.
5. Show only visible events ending on/after cutoff and starting within the
   configured 45-day review horizon. Overlap requires exact city and service
   date inside both event interval and horizon. Flight city is the existing
   Phase 1 catalog destination; no extra origin impact is invented.
6. Count affected hotel/flight rows and qualified rows per event. Overall counts
   union row IDs, even for overlapping events; repeated cutoff alternatives
   across days are not portfolio quantities or independent transactions.
7. Preserve the original Phase 5 forecasts and rank, with a bounded preview,
   never multiply them by the synthetic factors again.
8. Atomically publish deterministic watchlist.json, notices.json and a manifest.
   Verification rebuilds all snapshots from the sources; a rehashed false count
   still fails. API caches only successful verification; invalidation follows Phase 9.
9. Serve /api/v1/events?as_of=YYYY-MM-DD plus Event intelligence UI.

## Parameters and reasoning
| Setting | Default | Reason |
|---|---:|---|
| lookahead_days | 45 | Max positive simulator lead; inspect upcoming event dates at actual ranked checkpoints |
| surge_demand_ratio | 1.5 | Flag illustrative scenario demand factor at least 50% above normal |
| surge_price_ratio | 1.2 | Flag illustrative scenario price factor at least 20% above normal |
| disruption_demand_ratio | 0.75 | Flag illustrative factor implying at least 25% lower demand |
| disruption_price_ratio | 0.9 | Flag illustrative factor implying at least 10% lower price |
| preview_rows | 8 | Keep the per-event table bounded; snapshot count remains complete |

Downward thresholds take precedence if both directions are triggered. Otherwise
upward threshold gives surge_review; else monitor. These are explicit illustrative
review rules, not learned cutoffs or probabilities. No event confidence is fabricated.
Scenario multipliers in the original event file are already used in simulator and
feature builder. Quantile predictions are read unchanged, not multiplied again.

## External notice adapter (manual, not a live feed)
Optional operator-supplied array with explicit ID/title/city/kind/service interval,
published_at and first_seen_at in UTC, and HTTP(S) source URL. A published notice
does not appear until the recorded first-seen time is at or before the cutoff.
Importer bounds are 100 records, 512 KB, 366 days per notice; validates IDs,
timestamps, city taxonomy, duplicate source/city/date/kind and URL shape. No URL is
fetched and no remote content is interpreted. All notices are unverified assertions,
receive unverified_notice review, confidence and multipliers null. They are not
merged into forecasts or allocation. For a production feed, record immutable
ingestion timestamps, authenticate source/terms/licenses and implement a
revision/retraction policy. Current timestamps are operator assertions, not
independently proven point-in-time access.
The example JSON file is fictitious and uses example.invalid; it demonstrates the
contract only, not a real conference.

## Reproduction (Windows)
Keep existing data; there is no retraining or regeneration needed.
```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq scout-events
procure-iq verify-event-scout
procure-iq event-preview --as-of 2026-09-29
python -m uvicorn procure_iq.api.main:app --host 127.0.0.1 --port 8000
```
Open http://127.0.0.1:8000 and select Event intelligence, then 2026-09-29,
filter Disruption review and inspect Mumbai's record. The date is from the
default synthetic history, not a current real-world event.
For a separate operator import example (stop server only if changing its files):
```powershell
procure-iq scout-events --notices configs/scenarios/event_notice_example.json --out data/processed/events/scout-demo-notices-v1
procure-iq verify-event-scout data/processed/events/scout-demo-notices-v1
procure-iq event-preview data/processed/events/scout-demo-notices-v1 --as-of 2026-09-22
```
The dashboard reads scout-v1 by default. To use a real operator file for the
dashboard, generate scout-v1 with --notices on first use. For later revisions
generate a separate directory, verify it, stop the application, archive the
original scout-v1 and promote the verified directory. Never overwrite artifacts
automatically. Both directories are git-ignored. No live news fetched.

## Observed result (full synthetic local input)
87 cutoffs, 44,226 candidate rows audited, 4 distinct visible event IDs across
cutoffs, 136 event-cutoff notices (131 surge, 5 disruption), 77 cutoffs with visible
events, 432 unique-at-cutoff overlapping ranking rows, 73 qualified overlaps.
These are synthetic counts, not actual bookings or event effectiveness.
On 2026-09-29 the Mumbai weather scenario became visible; it overlaps 18 rows
at that checkpoint; the 0.35 demand and 0.9 price factors are synthetic inputs,
not new forecasts. Inspect phase_10_disruption_preview.json for details.
The illustrative imported notice is absent at 2026-09-21 midnight, visible at
2026-09-22, and synthetic event records are unchanged. Evidence saved in
docs/evidence/phase_10_*.

214 cumulative local unittest methods passed (16 new). Source tamper/rehash,
UTC/no-future data, bounded previews, overlap and missing-data checked, plus
verified API responses and JS interaction logic against actual payloads.
Node is only needed for the optional DOM-logic harness, not the dashboard.
Browser rendering, Windows Phase 10 pytest, Docker runtime, Ruff and hosted CI
remain unverified in this environment. No live external event access,
supplier integration, automatic retraining, causal lift, or purchase authority.
