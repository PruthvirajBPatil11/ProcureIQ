# ADR 0006: CPU histogram boosting and independently calibrated bounds

Status: accepted in Phase 4.

Use scikit-learn histogram gradient boosting for quantile forecasts and exposure-weighted
cancellation regression. LightGBM and XGBoost are alternatives, but were not installed in the
execution environment. Scikit-learn was available and supports the required quantile loss,
missing values, native categorical splits and thread controls. No external model API is needed.
Select from simpler seasonal, event-adjusted, current quote and grouped rate baselines on
validation; do not choose the family using held-out test scores. Separately fit lead-specific
widen-only conformal corrections. Use observable censored demand and quote targets and aggregate
cancellation share rather than fabricate latent demand or individual probabilities. Package the
encoders and chosen models in a trusted local joblib artifact plus checksummed metadata.
This is offline ML evaluation, not certified financial risk mitigation. Future production work:
data shift analysis, model registry/authenticated artifacts, cost-based model evaluation,
real data, calibration monitoring, inference SLAs, drift alerts and rollback.
