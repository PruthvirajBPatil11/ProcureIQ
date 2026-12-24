"""Compare locally generated H1 history with the verified reference."""
import hashlib
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
reference = json.loads((ROOT / "docs/evidence/h1_reference.json").read_text(encoding="utf-8"))
dataset = ROOT / "datasets/commercial_history/v1"
local = json.loads((dataset / "manifest.json").read_text(encoding="utf-8"))
expected = reference["reference_manifest"]
for field in ("schema_version","provenance","seed","start","end","counts","totals","source_market_hash","hotel_catalog_hash"):
    if local.get(field) != expected.get(field):
        raise SystemExit(f"Reference mismatch: {field}. Check source data and NumPy version.")
for name, expected_hash in reference["csv_content_sha256"].items():
    opener = gzip.open if name.endswith(".gz") else open
    h = hashlib.sha256()
    with opener(dataset / name, "rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    if h.hexdigest() != expected_hash:
        raise SystemExit(f"CSV content differs: {name}. Check source data, Python/NumPy and platform.")
print("H1 REFERENCE MATCH: all three complete CSV contents, counts, totals and source hashes match.")
