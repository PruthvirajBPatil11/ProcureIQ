# H2 — History-based probabilistic forecasting

## Goal and scope

The previous clean manager offered original demand simulation and an initial quantile model trained on simple synthetic labels. H2 adds a supervised ML engine trained on the richer H1 commercial history. It preserves the existing five-page manager, INR, simulator, earlier model, named hotels, event worker, optional Groq and audit ledger. No real TBO bookings, searches, prices or guarantees are implied.

### Data and features

H1 covers 79 product identities (45 named hotels and 34 directed simulated route products), 15 markets, 1,035 daily service dates from January 2024 through October 2026, 572,355 checkpoints and 81,765 final labels. Each checkpoint belongs to one product/service date and lead interval. H1 commercial fields are synthetic; its static passenger context and public calendar sources are separately archived.

H2 predicts from 22 numeric features (see `FEATURES` in the runtime):

| Features | Why |
|---|---|
| Product type | Seats and room-nights have distinct demand patterns |
| Month and weekday as sine/cosine pairs | Cyclic seasonality without artificial January/December or Sunday/Monday discontinuities |
| Lead bucket (1, 7, 30, 90, 180 or 365 days) | Booking curve and price timing |
| Three reconstructed calendar category flags | Local exact festival, national exact date, uncertain window; hypothetical source visibility |
| Prior 28 same-lead observations of cumulative searches, bookings, booking conversion, rejected requests, cancellation share, occupancy, sold-out flag, search and booking pace, retail and procurement quote, available units and capacity | Historical product-specific purchasing context and supply/demand patterns |

Booking conversion is booked/searches (inverse of look-to-book where nonzero). Historical rolling profiles are computed from earlier service dates at the same lead, so their observation dates are strictly before the forecast decision. No current snapshot for a future product/date is invented. Zero lead is excluded because H1 has no future booking interval for same-day forecasts. At runtime, selected travel dates use the greatest supported lead bucket not exceeding the actual lead. Weekly mode evaluates each remaining future day; other periods sample one representative date and at most one eligible distinct event date per month (or a selected focus date). This is **not exhaustive date coverage**.

The real archived passenger indices and tourism recommendations remain visible in the UI as context and in the legacy simulator. Their compilation/known-at dates are after the historical model test cutoffs, so H2 does not directly use those retrospective indices as point-in-time features. H1 generation itself used those static indices; synthetic evaluation therefore does not establish historical real-market accuracy. Calendar historical notice flags are synthetic assumptions, not evidence of real publication timing.

### Outputs and model choices

We use scikit-learn histogram gradient boosting for nonlinear relationships and interactions without heavy training infrastructure. Twelve regressors estimate P10/P50/P90 for four targets, and one binary classifier estimates whether a later checkpoint reaches sold-out or receives a blocked booking request. The latter does not mean an actual supplier is sold out now.

| Target | Label |
|---|---|
| Remaining gross requests | Final total booking requests minus cumulative accepted and rejected requests at decision checkpoint |
| Final retail quote | H1 synthetic service-day quoted selling price (INR) |
| Indicative purchase quote | Lower of two modeled supplier quote prices at the decision checkpoint, regardless of availability; not a confirmed executable quote |
| Full-cycle cancellation share | Total cancelled / gross bookings after service; proxy, not estimated cancellation specifically among future sales |
| Future sold-out/blocked-demand probability | Any later checkpoint reaches zero remaining capacity or records a rejected request |

Quantile regression uses pinball loss; median gives a central estimate; P10/P90 provide a nominal 80% interval, not guaranteed bounds. Parameters fixed before held-out evaluation: 65 boosting iterations, maximum 15 leaf nodes per tree, minimum 35 examples per leaf, learning rate 0.08, L2 regularization 0.2, fixed random seed 20261223. These favor small, smooth ensembles and practical inference latency; they are engineering choices, not claimed optimal hyperparameters. No test-set tuning. Portable numeric tree JSON (no executable pickle) is exported from trained sklearn trees, checked against sklearn predictions. Inference only needs numpy, already in the runtime lock. Artifacts are verified by checksum and market/hotel catalog fingerprints; invalid/missing models fail closed and the user can explicitly choose an older engine.

### Point-in-time evaluation

Rows sampled every third service day across every product and six supported leads. For validation, model training uses only labels available by April 1 2024 and earlier decisions; April–June 2024 decisions form validation. The final test-fit model uses only labels available by July 1 2025 and earlier decisions. Decisions from July 1 2025 onward are test, with labels never used to fit that model. Earlier snapshots are allowed when truly before decision. This uses a label-availability purge; split is not merely random or by service-date alone.

| Metric | H2 | Rolling mature-label mean |
|---|---:|---:|
| Demand median MAE (requests) | 4.072 | 4.337 |
| Final retail median MAE (₹) | 286.78 | 295.87 |
| Indicative acquisition median MAE (₹) | 116.86 | 124.64 |
| Cancellation-share median MAE (percentage points) | 3.397 | 3.450 |
| Future stockout Brier score | 0.10984 | 0.11514 |

Final training rows: 82,002; validation-fit rows: 9,954; validation records: 14,457; independent test decisions: 59,408. H2 demand MAE is about 6.1% lower than the rolling baseline. Demand P10–P90 coverage 78.25%; retail 82.40%; procurement quote 85.39%; cancellation 88.89%. These are empirical coverage figures (not calibrated joint coverage). Stockout average precision (PR-AUC summary) 0.6844 vs test positive rate 0.2233. Annual lead demand MAE is slightly worse than rolling baseline for both product types; validation retail and classifier performance also fail to improve on the rolling comparator. Review subgroups and calibration bins in `datasets/manager_forecast/v2/metrics.json`. No real-world commercial validation.

Additional reproducible retrospective comparison (same 59,408 held-out rows): H2 gross remaining-request MAE 4.072 versus previous-year seasonal mature-label mean 4.114 (1.0% lower). For a **net remaining-request proxy**, H2 MAE 3.880 versus original simulator 11.546 (all rows matched). The legacy simulator uses the retrospective archived passenger index and its net-demand median; H2 uses median gross requests times one minus the median full-cycle cancellation share. Actual proxy labels use final full-cycle cancellation share. This is a comparison of modeled demand on identical product/leads, not realized net sales or a counterfactual allocation. Seasonal naive is better on some horizons. Evidence: `docs/evidence/h2_baseline_comparison.json`. 

## Runtime and manager workflow

1. Manager selects budget, period, market, risk and History-based ML.
2. Verify calendar and hotel catalog, model checksum, model applicability and ledger cash.
3. Generate candidate dates and products. Each H2 forecast records its archived 28-observation profile, age, lead bucket, calendar flags, quantiles, stockout estimate and source. Latest service history ends 2026-10-31, so actual latest observation varies with lead. Aging archived history is **not** current market activity.
4. Use marginal quantiles to construct 20 assumed demand/price scenarios, including two adverse policy stresses; demand is reduced by the full-cycle cancellation proxy, net selling price by the existing fee assumption. Rank dependence is assumed; not a learned joint or calibrated risk model. The P50 acquisition price is a modeled indicative cost only.
5. Test existing integer lot sizes (5, 10, 20) and positive expected contribution. Mixed-integer risk optimizer applies budget, concentration, unique group and 90% modeled CVaR limits. A no-buy recommendation is valid, particularly near departure with small remaining demand or risk-adjusted loss. No user cash is deducted during generation.
6. Show plain-language reasons, sourced calendar and seasonality, modeled cost/sale estimates, risk and evidence age. Groq can select wording and ordering; all numbers and claims are deterministic and validated. Live provider events remain review-only; H3 adds bounded adjustment.
7. On explicit approval, verify model hash, input snapshot, ledger version, independently reconstruct scenario lots and audit. Record simulated purchases atomically; no supplier transactions or price changes are sent. Feedback cohorts used in planning and shadow evaluation are separated by forecasting engine. Performance accounting still reports aggregate recorded outcomes across modes.

In a local deterministic December 23, 2026 smoke comparison with ₹1,00,000 and Balanced risk, all markets: weekly had 450 candidates, no eligible profitable options; monthly had 300 candidates and 127 options but no positive risk-adjusted plan; quarterly had 450 candidates, 266 options and 2 selected lots (₹32,021.20 committed, ₹13,890.19 modeled expected contribution); yearly had 1,310 candidates, 1,097 options and 6 selected lots (₹95,613.25 committed, ₹51,091.39 modeled expected contribution; time-limit verified feasible, not proven optimal). These results are scenario estimates, not realized profit; future dates and solver conditions may differ.

Stockout predictions are explanatory only in H2; quote quantity/availability, timing versus waiting, price response and an actual supplier adapter are later stages H3/H4. The current portfolio optimizer still does not price the total risk of prior inventory; H5 adds that. Performance is test-set synthetic forecasting, not realized incremental portfolio profitability (H6).

## Installation and verification (Windows)

If you used the small H1 generator patch, keep the locally generated full history (or follow docs/H1_LOCAL_GENERATOR.md to generate it for retraining). Merge the patch into the clean project root, replacing matching source files. Retain `.env`, `.git`, all H1 data, v1 model, current SQLite data and Docker volumes. The model is already trained; no new packages are required to run it. Open your configured local manager URL (port 8000 or 8001, as set in .env).

```powershell
cd E:\ProcureIQ-Clean
docker compose up -d --build
docker compose ps
```

In Buying choose **History-based ML (demo)**; the earlier ML and original simulation can be selected independently. Initialize a budget if not already set, and choose quarterly/yearly, all cities, balanced, ₹100000 (within available ledger cash). Then inspect the reasons before confirming a simulated purchase.

Optional offline training (not needed for Docker; H1 full dataset must exist):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,forecast-training]"
python -m unittest discover -s tests -v
python scripts/commercial_history.py verify
python scripts/train_advanced_forecast.py --out data/manager_forecast/retrained-v2
python scripts/evaluate_advanced_baselines.py
```

Inspect retrained results before replacing the included verified model. The source version, summary, model checksums and test metrics are in `datasets/manager_forecast/v2/`. Training may take several minutes depending on hardware. No automatic model promotion. H1 dataset archive hashes must match the bundled model source for exact reproduction. Existing simulator/v1 functionality is preserved. Docker build itself must be verified on the user's machine (Docker unavailable in this workspace).

## Verification evidence

Full regression suite: **76 tests passed** (51.709 seconds), including history leakage checks, artifact corruption, four horizons, ML/simulator compatibility, engine-specific feedback, API roles, atomic simulated approval and ledger verification. JavaScript syntax check passed. See `docs/evidence/h2_tests.txt`. Docker was not available in the build workspace; verify startup locally.
