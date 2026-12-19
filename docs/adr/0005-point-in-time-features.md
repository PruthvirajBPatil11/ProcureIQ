# ADR 0005: Point-in-time features, separate targets, purged splits

Status: accepted in Phase 3.

Implement a reusable feature builder that accepts only the observed prefix, explicitly visible
events and completed history queryable strictly as-of cutoff. Construct outcomes through a
separate suffix function and physically separate label tables. Do not import oracle demand into
model inputs; accepted demand is censored, so label it as a proxy and report this limitation.
Use fixed allowlists and preserve missing values rather than filling from the future. Purge
immature labels between chronological splits. A small fixture proves later outcome changes do
not affect features, and completed history with future availability is excluded. Subsequent
training must fit transforms on train only, use validation for selection, and hold test aside.
