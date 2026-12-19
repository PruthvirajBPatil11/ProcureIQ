# ADR 0003: Separate observations from benchmark and oracle
Status: accepted in Phase 1.

An accepted booking is not latent demand. Clip synthetic requests at capacity and place hidden
demand only in a separate oracle file for controlled evaluation. A flight fare quote is not a
reservation; keep source-specific schemas and use only supported distributions. Do not invent
booking timestamps, TBO identities or source provenance. Track source hashes and calibration in
manifest. Require license review before using raw data. Use standard gzip CSVs for portable
offline ingestion initially; later adopt Parquet/DuckDB when analytical workload warrants.
