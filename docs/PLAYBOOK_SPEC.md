# Phase 7 playbook contract (schema v1)

## Scope
Input: a Phase 6 plan directory, deeply verified using the original plan verifier. Pick the
recorded base budget or an exact budget in a sweep; do not interpolate or change quantities.
Only the original as-of snapshot and saved forecasts/policy are used. No outcome labels,
model deserialization, retraining, new solver run or live order generation. The output
is one independent cutoff with no existing holdings. Synthetic provenance survives the
conversion; execution_authorized is always false.

## Outputs and verification
- playbook.json: typed Pydantic document with Decimal amounts, UTC times, one position per
  selected row, totals and exposure limits, risk, alternatives, checklist, policy and lineage.
- positions.csv: position-only projection for spreadsheet review.
- playbook.pdf: ReportLab human-readable summary, control page, one page per position,
  assumptions and SHA-256 lineage. PDF metadata uses invariant rendering (fixed embedded
  creation date); the actual UTC generation time is printed and recorded in JSON.
- playbook_manifest.json: identities, review policy, generation time, renderer version,
  bytes and SHA-256 of the three deliverables, and manifest fingerprint.

Publication uses a staging directory, validates all deliverables, then renames to the chosen
new output path. Verification reconstructs JSON and CSV from the source plan and archived
review policy, checks manifest and file hashes, and checks PDF header/trailer. PDF content is
not independently semantically attested; hashes are not signatures or access controls.
Keep the original source plan to verify; a new policy or regenerated file gets a new identity.

## Why these fields and defaults?
| Parameter | Default | Reason / boundary |
|---|---:|---|
| Quote review hours | 24 | Require frequent revalidation of a rapidly changing synthetic quote; not actual quote validity. |
| Service buffer hours | 6 | Reserve review time before service day UTC midnight; conservative illustrative proxy, not supplier timing. |
| Sales checkpoint days | 2 | Early review before service, allowing a decision to investigate alternatives. |
| Minimum sold share | 0.60 | Propose escalation when fewer than 60% of the allocated units are sold; demonstration threshold, not calibrated. |
| Max hotel alternatives | 5 | Keep non-binding inquiries focused and reviewable. |
| Minimum inquiry units | 10 | Match illustrative minimum-lot scale; not actual allotment terms. |
| Top-up pace threshold | 1.0 | Inquire only when observed prior-year pace ratio exceeds parity and other gates pass. |

Buy-by = min(cutoff + review hours, service date UTC midnight - service buffer).
No buy-by when the window is already closed. Checkpoint is normally service date minus 2
days; move to the first full day after cutoff if needed, or flag manual review if no full
pre-service day exists. Checkpoint target = ceiling(proposed units * sold share).
No actual supplier terms, release date or timezone are assumed.

## Economics and signals
Quantity, financed capital, expected modeled incremental contribution, scenario-weighted
expected sale quote, expected sold fraction, full-sell-through weight, loss weight and worst
regime contribution are derived from the preserved plan and scenarios. Net demand, central
addressable demand, observed search/booking counts, event count, cancellation forecast and
prior-year pace explain evidence, not causal attribution. Standalone acquisition ceiling is
the Phase 6 calculation, not an executable quote or proof of a feasible portfolio after a
price change. No calibrated probability of actual profit or sale is claimed. Preserve
same-budget greedy and no-prebuy comparators (not additive options).

## Proposed trigger semantics
Changed quote, ceiling breached, deadline elapsed, capacity shortfall, median sell-through
below inherited gate, cancellation forecast over gate, and sales checkpoint shortfall can
propose holds/re-optimization or review of contract-permitted exits. Portfolio CVaR beyond
the cap or cumulative realized incremental loss at/above the cap can propose a freeze and
escalation. All are proposed_not_monitored. Phase 8 must track holdings and actual synthetic
chronology before evaluating such controls; no automatic stop or exit is implied.

Hotel alternatives use observed eligibility and central addressable demand/capacity.
Allotment terms and top-up terms remain unconfirmed; top-up requires above-parity observed
pace when present. These are requests to investigate, not additional purchases, agreed
contracts, or priced alternatives. Human reviewers must check currency, actual availability,
conditions, capital, risk and current forecasts, and obtain governed approval.
