# H6 — Historical policy replay (synthetic business validation)

## Why

A forecast can have lower MAE but still recommend a worse procurement portfolio. H6 evaluates the full **forecast → archived quote → lot selection / price / wait check → risk-controlled allocation → settlement** sequence on held-out synthetic records. It does not spend or modify a manager's real or simulated dashboard balance. It does not change the default forecast method, retrain on test outcomes, or connect to any supplier.

## Fixed experiment

- Initial budget ₹10,00,000 independently for each strategy/horizon, Balanced policy (10% modeled risk limit), same H4 and H5 controls. No reinvestment above the original capital envelope; receipts from mature inventory can replenish cash. The user may change the input budget for a separate sensitivity run.
- Common service dates 1 July through 21 October 2026, every 14 days: nine cohorts × 79 products per horizon (45 hotels, 34 routes in 15 markets). The full archive ends 31 October. Annual 365-day, quarterly 90-day, monthly 30-day, weekly 7-day decisions are separate experiments with the same service dates. **Never add their profits or purchases**, because service dates recur across horizons. The sample is not exhaustive.
- H2 frozen model training labels available by 1 July 2025. Earliest replay cutoff is 1 July 2025. Model, H1 and catalog checksums checked. Recreate all 28 prior same-lead feature rows; discard the bundled later runtime profile. Historical flags use H1 simulated announcement timing. No future passenger statistics or live provider feeds.
- H1 supplier archive has two simulated quotes sharing one capacity pool. Select the cheapest supplier with at least five units and use only its quantity; ties prefer more units. Do not combine quotes, fabricate a future quote or buy when unavailable. The existing H4 normalized quote shape is used; minimum and step of five and 30-minute TTL are replay policy assumptions. This is not a supplier integration.
- All buy strategies share H4's lot/price/wait gates, the archived quote and H5 portfolio accounting. For annual/quarterly/monthly/weekly separately, examine the same dates at exactly one lead. A deferred lot is not executed or revisited; this does **not** test the multi-stage timing strategy.
- No manager database, credential, event feed or LLM calls. The engine runs offline and writes an isolated JSON report.

| Policy | Decision rule |
|---|---|
| Buy none | No capital committed; reference for the dedicated prepaid channel only. |
| Seasonal greedy | Prior-year ±14-day mature label distribution (fallback last 28 mature dates), five-unit lots ranked by expected ROI; retain only positions passing H4 and H5 constraints. No fitting on later data. |
| Simulation | Original deterministic simulator formula with neutral seasonal index 100 because the current archived passenger context was compiled after the historical cutoffs. H4 pricing/timing and H5 MILP applied. This is a point-in-time-safe comparator, **not an exact replay of the live dashboard's seasonal index**. |
| History ML | Frozen H2 quantile trees, historical profile and provisional calendar flags; existing scenario transform, H4 pricing/timing and H5 MILP. |

One-second solver limit per replay decision; status distinguishes time-limited verified feasible solutions and optimal-within-gap, plus no-plan or constraint rejection. Runtime H5 policy retains its original solver time. All selected lots receive exact original audit plus whole portfolio audit. Existing positions are valued conservatively with H5 runoff. Per-city/type/supplier caps apply across outstanding positions and new purchases. Hotels within a city/service date remain mutually exclusive (the same conservative overlap rule as Buying). No order is executed.

## Settlement and measures

Purchase debits full lot cost immediately. The next day after service, make an isolated counterfactual settlement using held-out H1 final retail and remaining gross booking requests. The net remaining-request proxy is the integer floor of gross remaining requests multiplied by one minus the observed full-cycle cancellation share. This share is NOT specifically a future-booking cancellation rate. H1 original booking activity is not re-simulated by the action. Allocate only up to prepaid units; no additional demand from markdown. Realized unit price in replay is the smaller of proposed ask and observed synthetic final retail, less the 3% fee. All unsold stock expires with zero salvage. No daily sales or early cash releases are assumed. At every decision/settlement, cash + outstanding at cost must equal initial cash + accumulated synthetic contribution. Outstanding acquisition cost cannot exceed initial budget.

- **Contribution:** net receipts minus cost of all bought units, including expiry. No finance/tax/storage or normal non-prepay channel revenues beyond the assumed fee. It is a dedicated prepaid-channel counterfactual, not verified incremental company P&L.
- **Utilization:** sold / bought; unavailable when no purchases. **Prebuy coverage:** sold / aggregate net remaining-request proxy across all 79 products per comparison (including not purchased). Uncovered proxy = denominator minus sold, not true market stockouts.
- **Stockout evidence:** actual H1 later rejected requests and number of product/dates with later rejections; selected lots with more proxy demand than available prepaid units; upper bound min(sold, blocked) per purchased product-date. This bound does not prove actual recovered bookings: prepaid purchases use the same simulated supply pool and could displace ordinary sales. Never claim TBO availability uplift or real incremental fill from it.
- **Risk:** loss cohorts, worst cohort, capital peak, minimum cash, cost-basis equity drawdown measured at replay decision/settlement batches, expired units and stress contribution. Stress reprices the exact same selected trades with 20% lower net proxy demand and 15% lower market price. It is a static sensitivity test, not a second adaptive policy, a forecast probability, or a recalibrated risk limit.
- **Drift indicator:** compare first four vs remaining five cohorts' mean gross requests, H2/seasonal gross MAE, and simulation net MAE separately. These small-sample differences are warning indicators, not formal drift tests or retuning criteria.
- Paired service-date contribution deltas, wins, ties, losses; includes zero purchases and failed candidate cohorts. No cherry-picking.

## H6.1 — Windows archive portability hotfix

The original H6 compared exact compressed-file SHA-256 hashes and the original manifest byte hash. This can reject an identical H1 dataset generated on Windows: gzip framing/compression may differ, and JSON may use CRLF instead of LF. H6.1 preserves exact-byte verification when possible. When those hashes differ, the shipped H2 model can use a second verification path with independently pinned reference SHA-256 hashes from its original H1 training archive:

1. Verify the local H1 manifest's raw hashes, catalog, timestamps and accounting through the existing loader.
2. Require the original shipped H2 model manifest for the portable path, with identical market/hotel catalog identifiers.
3. Match all three normalized CSV content hashes (gzip decompressed and newline normalized, no record or field modifications) and the full manifest metadata excluding only local raw-file checksums.
4. Independently verify the H2 model payload, catalog hashes and training freeze.

The output identifies the mode as `exact_archive_bytes` or `verified_portable_content`. It retains the local file SHA-256 hashes and the original training file and manifest fingerprints. Recompression and formatting alone can pass; changed data, different metadata or a different H2 training archive cannot. The portable reference applies only to the original shipped H2 model. This does not prove commercial validity or establish identity for arbitrary retrained models.

If there is still a mismatch, the exception identifies whether the dataset content, metadata, or model differs. Do not alter dataset/model manifest hashes to bypass the gate. Restore the exact matching source archive or generate a matched model using the original training cutoff. A genuine data mismatch cannot be fixed by ignoring checksums.

## Evidence and interpretation

See `docs/evidence/h6_replay.json`: source and model hashes, policy, cohorts, trade-level acquisitions/settlements, decision results and exact paired differences. See `docs/evidence/h6_tests.txt` for regression results. Compare portfolios on the **same** test data, not hand-selected examples. Synthetic success is only a technical demonstration; failure is evidence too. Do not switch engines or tune policy on these test results and then claim fresh independent performance.

### Results on the frozen 9-cohort sample (₹10 lakh each)

| Horizon | Buy none | Seasonal greedy | Simulator | History ML |
|---|---:|---:|---:|---:|
| Yearly | ₹0 | ₹2,33,074.35 | ₹78,272.02 | ₹1,80,418.55 |
| Quarterly | ₹0 | ₹2,72,727.39 | ₹1,90,102.97 | ₹2,66,611.36 |
| Monthly | ₹0 | ₹1,12,172.25 | ₹2,71,786.34 | ₹11,219.33 |
| Weekly | ₹0 | ₹0 | ₹2,84,305.71 | ₹0 |

The table is synthetic prepaid-channel contribution, not company incremental profit. H2 was more accurate than the seasonal gross-request baseline on these cohorts but did not produce the highest contribution in any horizon. H4's short-lead economics gate and H5's outstanding-risk limits frequently produced no buy; seven of nine yearly and quarterly ML decisions were blocked by existing portfolio limits. Weekly simulation sold 392 of 465 prepaid units, expired 73, and under fixed-trade stress dropped from ₹2,84,305.71 to **−₹1,43,229.35**. The no-buy weekly H2 policy had zero prebuy availability and zero simulated loss. Yearly/quarterly H2 stress contributions stayed positive at ₹1,09,453.68 and ₹1,58,370.03, respectively. This is evidence of coverage/downside trade-offs, not a basis to tune the test or approve actual purchases. The next validation must use untouched outcomes.

The independent report reconciler checked 144 policy decisions and 247 settled lots across four independent horizons, including cash envelope, timing, cohort totals and paired deltas. Full regression suite: **107 tests passed** in 41.041 seconds in the Linux/Python 3.12 workspace; Docker and Windows not run here. The user confirmed H5 Docker API readiness on port 8001 before this patch. H6 has no changed service configuration.

## Run locally — Windows

Merge H6 over H5. Keep `.env`, `.git`, existing datasets, model files, SQLite state and Docker volumes. No new dependency or retraining for this patch. The replay script uses Python/numpy/SciPy already installed.

```powershell
cd E:\ProcureIQ-Clean
python -m pytest -q
python scripts/commercial_history.py verify
python scripts/replay_procurement.py
python scripts/verify_replay.py data/replay/h6-report.json
```

Report: `data/replay/h6-report.json`. The full report can take a few minutes. If the H1 archive is absent, use `python scripts/commercial_history.py build` to generate the original full archive. Replay refuses mismatched archive/model hashes; do not bypass the check. If generation differs from the bundled source, reproduce H1 and train a matched H2 model with the original freeze before attempting a new replay. Do not automatically promote retrained models.

Optional separate budget sensitivity (₹1,00,000, entered in integer paise):

```powershell
python scripts/replay_procurement.py --budget-paise 10000000 --out data/replay/h6-budget-1lakh.json
```

The dashboard remains unchanged: H6 is offline validation; Docker isn't necessary for replay. Rebuild with `docker compose up -d --build` after merging code when ready. Never run a second app on the same occupied port; use your configured host port (8001 on the current machine). No Docker rebuild required just to read the offline report.

## Next step (H7)

Production-oriented workflow and verification: surface concise evidence without fake accuracy/profit claims, validate all four horizons, manager approvals, persistence, event health, access control, operational monitoring, backup/restore, Docker and final engineering documentation. Because policy performance differs by horizon, neither ML nor simulation should be presented as universally superior. A later study should pre-register horizon-specific policy changes, generate independent seed/holdout outcomes and obtain approved real TBO history and supplier sandbox access before any commercial signoff.
