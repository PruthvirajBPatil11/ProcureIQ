# ADR 0013 — Explain predictions offline and audit decisions separately

**Accepted.** Use exact group-level interventional Shapley over the public
prediction bundle instead of estimator-internal feature importances, TreeSHAP
or an LLM. Eight groups / four train-only references / 32-row cap provide a
bounded, reproducible local explanation for any recorded test row and all
three central outputs. This preserves selected baseline models as well as
GBMs, and includes postprocessing. Interventional group hybrids can be
off-manifold; no claim of causality or global importance. Keep attribution
computation offline because joblib is executable. Serve verified JSON plus
deterministic ranking gates, exposure headroom and fixed-lot sensitivity.
Optional deep verification reruns model predictions only after explicit trust.
Do not change forecast inputs, thresholds, MILP or provider integrations.
