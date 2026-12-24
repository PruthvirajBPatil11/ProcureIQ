"""Byte-exact or independently content-equivalent H1/H2 binding for H6.

The portable reference is pinned to the original distributed H2 manifest.
A regenerated dataset is NOT accepted merely because it has the same seed,
row counts, or a self-consistent manifest.
"""
from hashlib import sha256
import gzip
import json
from pathlib import Path

from .commercial_history import digest, FILES

# Computed from the exact H1 archive used to train the shipped H2 model,
# not from the user's regenerated archive. Canonical JSON + normalized UTF-8
# text hashes allow only compression framing / newline differences.
REFERENCE_MODEL_MANIFEST = "19d078ae9242fbcad94f0b76f806cbcd769850ee6873fea2c77b39d64bbb471f"
REFERENCE_HISTORY_METADATA = "1adf446675f521df293520e6962e48b559d83e91f6f1e95fda99f727787d00bc"
REFERENCE_CONTENT = {
    "checkpoints.csv.gz": "1e361d62cf4a318f2621d78ce34022403586b750233fe75e92960914515418ce",
    "outcomes.csv.gz": "d4453818cb605e251c0c79b3e48a5112f03bbaa846be93a8e94fd55196c5c703",
    "products.csv": "da4855536f7f40c6541959bf6fef45df60b23337e38b6fdb16e822a97e55a02a",
}


def json_hash(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":")).encode("utf-8")).hexdigest()


def content_hash(path: Path):
    """Hash decoded CSV text with universal newline handling; no field changes."""
    opener = gzip.open if path.suffix == ".gz" else open
    h = sha256()
    with opener(path, "rt", encoding="utf-8", newline=None) as reader:
        for chunk in iter(lambda: reader.read(1 << 20), ""):
            h.update(chunk.encode("utf-8"))
    return h.hexdigest()


def verify_binding(history: Path, manifest: dict, model_manifest: dict):
    """Call after read_history has verified local byte hashes and schema.

    The model payload hash and catalog fingerprints are checked independently
    by load_advanced immediately afterwards.
    """
    if (model_manifest["market_hash"] != manifest["source_market_hash"] or
            model_manifest["hotel_hash"] != manifest["hotel_catalog_hash"]):
        raise ValueError("Replay model / history mismatch: market or hotel catalog differs.")
    if (model_manifest["h1_file_sha256"] == manifest["sha256"] and
            model_manifest["h1_manifest_sha256"] == digest(history / "manifest.json")):
        return {"mode": "exact_archive_bytes",
                "training_archive_sha256": model_manifest["h1_file_sha256"],
                "training_manifest_sha256": model_manifest["h1_manifest_sha256"]}
    if json_hash(model_manifest) != REFERENCE_MODEL_MANIFEST:
        raise ValueError("Replay model / history mismatch: not the original shipped H2 model; "
                         "portable reference unavailable. Use the exact archive for this model.")
    # The whole manifest is bound except the local raw hashes. read_history
    # still checks each of those hashes against the actual local bytes.
    metadata = json_hash({k: v for k, v in manifest.items() if k != "sha256"})
    actual = {n: content_hash(history / n) for n in FILES}
    mismatches = [n for n in FILES if actual[n] != REFERENCE_CONTENT[n]]
    if metadata != REFERENCE_HISTORY_METADATA or mismatches:
        details = ", ".join(mismatches) or "manifest metadata"
        if metadata != REFERENCE_HISTORY_METADATA and mismatches:
            details += ", manifest metadata"
        raise ValueError("Replay model / history mismatch: original training content differs in "
                         f"{details}. Restore the matching H1 archive; do not edit hashes or "
                         "retrain on held-out outcomes to bypass this check.")
    return {"mode": "verified_portable_content",
            "training_archive_sha256": model_manifest["h1_file_sha256"],
            "training_manifest_sha256": model_manifest["h1_manifest_sha256"],
            "normalized_content_sha256": actual,
            "normalized_metadata_sha256": metadata}
