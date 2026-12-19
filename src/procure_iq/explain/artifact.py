"""Generate and verify bounded, read-only explanation artifacts; trusted pickle is offline only."""

from datetime import date
import hashlib
import json
from pathlib import Path
import tempfile
import os

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from procure_iq.data.simulator.storage import json_digest
from procure_iq.features.storage import verify_features
from procure_iq.features.contracts import MODEL_COLUMNS, NUMERIC_COLUMNS
from procure_iq.forecast.bundle import load_local_bundle
from procure_iq.pipelines.rank import verify_ranking
from procure_iq.pipelines.train import verify_forecasts
from procure_iq.simulate.market import read_rows
from procure_iq.explain.shapley import (
    ADDITIVE_TOL, GROUPS, MAX_ROWS, METHOD, PREDICTION_TOL, REFERENCE_COUNT, TARGETS, explain,
)

DEFAULT = Path("data/processed/explanations/explanations-v1.json")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Attribution(Strict):
    baseline: float
    prediction: float
    contributions: dict[str, float]


class ExplainedRow(Strict):
    row_id: str
    reference_ids: list[str] = Field(min_length=REFERENCE_COUNT, max_length=REFERENCE_COUNT)
    outputs: dict[str, Attribution]


def ranking_rows(path):
    verify_ranking(path)
    manifest = json.loads((path / "ranking_manifest.json").read_text(encoding="utf-8"))
    rows = {r["row_id"]: r for r in read_rows(path / "opportunities.csv.gz")}
    return manifest, rows


def choose_rows(rows, as_of=None, requested=()):
    if requested:
        selected = list(requested)
    else:
        cutoff = as_of or min(date.fromisoformat(r["observed_at"][:10]) for r in rows.values())
        cohort = [r for r in rows.values() if r["observed_at"][:10] == cutoff.isoformat()]
        selected = []
        for kind in ("hotel", "flight"):
            subset = [r for r in cohort if r["product_type"] == kind]
            selected += [r["row_id"] for r in subset if r["qualified"] == "True"][:2]
            selected += [r["row_id"] for r in subset
                         if r["qualified"] == "False" and int(r["evaluated_units"]) > 0][:1]
            selected += [r["row_id"] for r in subset if int(r["evaluated_units"]) == 0][:1]
    if (not 1 <= len(selected) <= MAX_ROWS or len(set(selected)) != len(selected)
            or any(r not in rows for r in selected)):
        raise ValueError("select 1..32 unique eligible held-out ranking rows")
    return selected


def select_features(path, ids, rows, validation_start):
    # All reference service dates must mature before validation, not just observations.
    # Stable SHA256 order avoids random-state/library-dependent sample selection.
    groups = {(rows[i]["product_type"], rows[i]["lead_days"]): [] for i in ids}
    chosen = {}
    for r in read_rows(path / "features.csv.gz"):
        key = (r["product_type"], r["lead_days"])
        if r["row_id"] in ids:
            if r["split"] != "test" or r["row_id"] in chosen:
                raise ValueError("selected row is not a unique held-out feature")
            ranked = rows[r["row_id"]]
            if any(r[k] != ranked[k] for k in ("product_id", "service_date", "product_type", "lead_days", "currency")):
                raise ValueError("ranking/feature identity mismatch")
            if r["observed_at"][:10] != ranked["observed_at"][:10]:
                raise ValueError("ranking/feature cutoff mismatch")
            chosen[r["row_id"]] = r
        if key in groups and r["split"] == "train" and r["service_date"] < validation_start:
            value = hashlib.sha256(("phase11-v1:" + r["row_id"]).encode()).hexdigest()
            pool = groups[key]
            if len(pool) < REFERENCE_COUNT or value < pool[-1][0]:
                pool.append((value, r))
                pool.sort(key=lambda pair: pair[0])
                del pool[REFERENCE_COUNT:]
    if set(chosen) != set(ids) or any(len(p) != REFERENCE_COUNT for p in groups.values()):
        raise ValueError("insufficient eligible training reference or test rows")
    return chosen, groups


def feature_frame(rows):
    # Parse only the approved feature input columns with the same numeric and
    # null semantics as the training loader; leave metadata and labels outside.
    parsed = []
    for row in rows:
        fields = {}
        for k in MODEL_COLUMNS:
            value = row[k]
            if k in NUMERIC_COLUMNS:
                fields[k] = (np.nan if value == "" else 1.0 if value == "True" else
                             0.0 if value == "False" else float(value))
            else:
                fields[k] = value or None
        parsed.append(fields)
    return pd.DataFrame(parsed)


def calculate(ranking, features, forecasts, *, requested=(), as_of=None, trust=False):
    if not trust:
        raise ValueError("explicit --trust-local-artifact required for locally generated models")
    rm, rows = ranking_rows(ranking)
    fm = verify_features(features)
    pm = verify_forecasts(forecasts)
    for key, value in (("feature_set_id", fm["feature_set_id"]), ("forecast_id", pm["forecast_id"])):
        if rm[key] != value:
            raise ValueError("explanation source lineage mismatch")
    fmeta = json.loads((features/"feature_manifest.json").read_text(encoding="utf-8"))
    pmeta = json.loads((forecasts/"forecast_manifest.json").read_text(encoding="utf-8"))
    if (pmeta["feature_set_id"] != rm["feature_set_id"] or pmeta["dataset_id"] != rm["dataset_id"]
            or fmeta["dataset_id"] != rm["dataset_id"] or fmeta["preview_only"]
            or pmeta["split_boundaries"] != fmeta["split_boundaries"]
            or fmeta["split_boundaries"] != rm["split_boundaries"]):
        raise ValueError("incompatible feature/forecast/ranking provenance")
    ids = choose_rows(rows, as_of, requested)
    selected, backgrounds = select_features(features, ids, rows, fmeta["split_boundaries"]["validation_start"][:10])
    bundle = load_local_bundle(forecasts, trust_local_artifact=True)
    result = []
    for row_id in ids:
        row = selected[row_id]
        refs = [r for _, r in backgrounds[(row["product_type"], row["lead_days"])]]
        # CSV strings: empty categorical/numeric fields become NaN like the training loader.
        inputs = feature_frame([row])
        reference_frame = feature_frame(refs)
        value = ExplainedRow(row_id=row_id, reference_ids=[r["row_id"] for r in refs],
                             outputs=explain(bundle, inputs, reference_frame))
        validate_row(value, rows[row_id])
        result.append(value.model_dump(mode="json"))
    payload = {"schema_version": 1, "method": METHOD, "provenance": "synthetic_not_tbo",
               "ranking_id": rm["ranking_id"], "forecast_id": rm["forecast_id"],
               "feature_set_id": rm["feature_set_id"], "groups": {k:list(v) for k,v in GROUPS.items()},
               "rows": result, "execution_authorized": False}
    return payload | {"explanation_id": json_digest(payload)}


def validate_row(row, ranked):
    if row.row_id != ranked["row_id"] or set(row.outputs) != set(TARGETS):
        raise ValueError("explanation row/output mismatch")
    if len(set(row.reference_ids)) != REFERENCE_COUNT or row.row_id in row.reference_ids:
        raise ValueError("invalid reference IDs")
    for key, output in row.outputs.items():
        if set(output.contributions) != set(GROUPS):
            raise ValueError("explanation group mismatch")
        if abs(output.prediction - float(ranked[key])) > PREDICTION_TOL:
            raise ValueError("explanation prediction differs from saved forecast")
        if abs(output.baseline + sum(output.contributions.values()) - output.prediction) > ADDITIVE_TOL:
            raise ValueError("explanation additivity mismatch")


def verify_payload(path, manifest, rows):
    if path.stat().st_size > 2_000_000:
        raise ValueError("explanation artifact exceeds size limit")
    doc = json.loads(path.read_text(encoding="utf-8"))
    fingerprint = doc.pop("explanation_id")
    if json_digest(doc) != fingerprint:
        raise ValueError("explanation fingerprint mismatch")
    if (set(doc) != {"schema_version","method","provenance","ranking_id","forecast_id","feature_set_id",
                     "groups","rows","execution_authorized"} or doc["schema_version"] != 1
            or doc["method"] != METHOD or doc["provenance"] != "synthetic_not_tbo"
            or doc["execution_authorized"] is not False or doc["groups"] != {k:list(v) for k,v in GROUPS.items()}
            or any(doc[k] != manifest[k] for k in ("ranking_id","forecast_id","feature_set_id"))
            or not 1 <= len(doc["rows"]) <= MAX_ROWS):
        raise ValueError("explanation artifact contract/lineage mismatch")
    seen = {}
    for entry in doc["rows"]:
        row = ExplainedRow.model_validate(entry)
        if row.row_id in seen or row.row_id not in rows:
            raise ValueError("duplicate or unknown explanation row")
        ranked = rows[row.row_id]
        if not isinstance(ranked, dict):
            ranked = ranked.model_dump()
        validate_row(row, ranked)
        seen[row.row_id] = row
    return fingerprint, seen


def publish(output, payload, replace=False):
    if output.exists() and not replace:
        raise FileExistsError("explanation file already exists; choose --out or explicitly --replace")
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=output.parent, prefix=".explanation-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, allow_nan=False)
            handle.write("\n")
        if output.exists() and not replace:
            raise FileExistsError("explanation destination already exists")
        os.replace(temp, output)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
