# Phase 8 — live-style chronological market replay

## Purpose
Phase 6 optimizes one cutoff with no existing holdings. Phase 8 repeatedly considers the
next observed forecast snapshot while accounting for outstanding virtual inventory,
remaining cash, concentration exposures and marked portfolio risk. Purchases and
settlements form a revolving-capital ledger. It is an offline replay of synthetic history,
not a real-time TBO connection or a system that places purchase orders.

## Implemented
- Verified source ranking + feature lineage and cutoff-safe candidate/label pairing.
- A maturity feed releases settlement labels only on their declared service-date cutoff.
- A rolling MILP of new integer sizes with fixed held capital, slots, city, supplier and
  route exposures. Exact Decimal audit, feasible greedy fallback and comparator.
- Daily cash, financed commitments, realized incremental/cash contribution and cost equity;
  settled units, unsold salvage, opportunity commission and drawdown.
- Latest checkpoint-based position marks; review-only alerts and a permanent simulated
  freeze on portfolio CVaR/realized loss breach. Existing prepaid positions settle normally.
- Explicit adverse stress test and chronological event log.
- JSON/CSV journals and SHA-256 manifest; reconstruct all accounting and decisions
  without rerunning the MILP or loading pickled models.

## Measured local results
The default synthetic held-out cohort spans 87 decision cutoffs from 2026-09-20 to
2026-12-15, with 3 additional run-off days ending 2026-12-18. Four independently funded
90-day runs; don't add their profits or compare unlike capital budgets as a strategy test.

| Run | Starting budget USD | Purchases | Units bought / sold | Peak commitment USD | Incremental P&L USD | Freeze |
|---|---:|---:|---:|---:|---:|---|
| Balanced MILP | 1,000,000 | 30 | 609 / 571 | 22,373.00 | 42,996.48 | None |
| Small MILP | 5,000 | 15 | 164 / 161 | 4,991.95 | 11,382.51 | None |
| Small greedy | 5,000 | 16 | 160 / 157 | 4,804.70 | 10,370.96 | None |
| Small severe stress MILP | 5,000 | 6 | 62 / 8 | 4,990.98 | -4,324.42 | 2026-09-21 |

All normal runs have zero modeled aggregate CVaR and zero realized drawdown in this
particular synthetic history; this is not a performance or loss guarantee. The default
max-active-position constraint binds for 84 dates; it purchases on just three dates.
Small normal MILP's simulated contribution is $1,011.55 (about 9.75%) higher than greedy
for this one path. Both are synthetic, not evidence of general commercial superiority.
Cash contribution differs from incremental contribution because incremental deducts
foregone commission. All runs finish with zero holdings.

## Stress test
Stress begins on 2026-09-21: 90% reduction in modeled/settlement addressable demand,
50% reduction in sale quote proxy. These are intentionally severe demonstration factors,
not estimated likelihoods. On the first day the normal and stressed $5k plans purchase
six positions using $4,990.98. On the next day the stressed mark has modeled CVaR
$4,423.112, beyond the $500 target. Freeze latches for 89 days and no more purchases
occur. Six positions get median sell-through reviews and six get checkpoint reviews.
All are settled at service time; final incremental loss $4,324.42 and ending cash $749.64.
The realized loss exceeds the target because virtual pre-buy positions cannot be
assumed liquidatable early. This is a successful freeze-control demonstration, not
a successful loss cap or a profitable strategy.

## Validation
188 local unittest methods passed (16 new methods), including:
- Maturity-only release; modifying future label values does not change earlier decisions.
- All days' cash and capital reconciliation, budget/concentration limits and unique holdings.
- Stress begins only on configured date; freeze prevents any subsequent purchase.
- No-prebuy comparison, runoff after purchase window, no future cutoff and invalid stress.
- Full semantic reconstruction with no solver or pickle; wrong source mismatch, file
  tamper and rehashed false P&L rejected.
See docs/evidence/phase_08_* for run receipts, manifest, daily ledger, stress events and
unit/integration evidence. Health is liveness only. Windows verification, Docker,
hosted CI and actual commercial validation remain pending.

## Run on Windows
Keep all previous generated files.
```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq live-replay
procure-iq verify-replay data/processed/replays/replay-v1
procure-iq live-replay --budget 5000 --out data/processed/replays/normal-small-v1
procure-iq verify-replay data/processed/replays/normal-small-v1
procure-iq live-replay --budget 5000 --settings configs/replay_stress.yaml --out data/processed/replays/stress-v1
procure-iq verify-replay data/processed/replays/stress-v1
Select-String -Path data/processed/replays/stress-v1/events.jsonl -Pattern "stop_loss_freeze"
```
Optional greedy: `procure-iq live-replay --policy greedy --budget 5000 --out data/processed/replays/greedy-small-v1`.
See REPLAY_SPEC.md for equations, asset semantics, parameters and limitations.
