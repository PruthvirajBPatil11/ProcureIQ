"""Generate paired feature/label artifacts with strict temporal and integrity checks."""

from collections import Counter, defaultdict
from collections.abc import Iterator
import csv
import gzip
from contextlib import ExitStack
from datetime import date, datetime, time, timedelta, timezone
import itertools
import json
from pathlib import Path
import shutil
import tempfile

from procure_iq.core.config import AppConfig
from procure_iq.data.contracts import InventoryItem, MarketEvent, MarketObservation
from procure_iq.data.simulator.storage import json_digest, open_writer, dump, verify_world
from procure_iq.data.sources.priors import hash_file
from procure_iq.features.build import build_feature, build_label
from procure_iq.features.contracts import (
    FeatureRow, LabelRow, MODEL_COLUMNS, METADATA_COLUMNS, NUMERIC_COLUMNS,
    CATEGORICAL_COLUMNS, TARGET_COLUMNS,
)
from procure_iq.features.history import CompletedHistory
from procure_iq.features.settings import FeatureSettings
from procure_iq.features.splits import SplitBoundaries
from procure_iq.simulate.market import read_rows


def _catalog(dataset: Path) -> dict[str, InventoryItem]:
    result = {}
    for row in read_rows(dataset / "catalog.csv.gz"):
        for field in ("rate_plan", "route", "departure_hour"):
            row[field] = row[field] or None
        item = InventoryItem.model_validate(row)
        if item.product_id in result:
            raise ValueError("duplicate catalog product")
        result[item.product_id] = item
    return result


def _events(dataset: Path) -> dict[str, tuple[MarketEvent, ...]]:
    grouped = defaultdict(list)
    seen = set()
    for row in read_rows(dataset / "events.csv.gz"):
        event = MarketEvent.model_validate(row)
        if event.event_id in seen:
            raise ValueError("duplicate event id")
        seen.add(event.event_id)
        grouped[event.city].append(event)
    return {city: tuple(rows) for city, rows in grouped.items()}


def _groups(dataset: Path, leads: tuple[int, ...]) -> Iterator[tuple[str, date, tuple]]:
    def key(row: dict) -> tuple[date, str]:
        return date.fromisoformat(row["stay_date"]), row["product_id"]

    seen = set()
    previous_day = None
    for (stay, product), rows in itertools.groupby(
        read_rows(dataset / "market_observations.csv.gz"), key=key,
    ):
        if (stay, product) in seen or (previous_day is not None and stay < previous_day):
            raise ValueError("market groups must be unique and service dates chronological")
        seen.add((stay, product))
        previous_day = stay
        snapshots = tuple(MarketObservation.model_validate(row) for row in rows)
        if tuple(row.lead_days for row in snapshots) != leads:
            raise ValueError(f"incomplete lead checkpoints for {product} {stay}")
        if snapshots[0].starting_confirmed != 0:
            raise ValueError("first checkpoint must start with zero confirmations")
        if any(a.confirmed != b.starting_confirmed or a.observed_at >= b.observed_at
               for a, b in zip(snapshots, snapshots[1:])):
            raise ValueError("market observation roll-forward or timestamps invalid")
        yield product, stay, snapshots


def build_features(
    dataset: Path, output: Path, config: AppConfig, settings: FeatureSettings,
    *, limit_days: int | None = None,
) -> dict:
    """Scan only observed market/catalog/event tables; labels are a separate output."""
    if output.exists():
        raise FileExistsError(f"output already exists: {output}; choose a new directory")
    if limit_days is not None and limit_days <= 0:
        raise ValueError("limit_days must be positive")
    verified = verify_world(dataset)
    raw = json.loads((dataset / "manifest.json").read_text(encoding="utf-8"))
    if raw["provenance"] != "synthetic_not_tbo" or raw["currency"] != config.budget.currency:
        raise ValueError("unsupported provenance or currency mismatch")
    leads = tuple(raw["settings"]["lead_days"])
    if not leads or leads[-1] != 0 or settings.comparison_lag_days <= max(leads):
        raise ValueError("comparison date must mature before earliest lead decision")
    start = date.fromisoformat(raw["service_start"])
    end = date.fromisoformat(raw["service_end_exclusive"])
    target_start = start if limit_days is None else max(start, end - timedelta(days=limit_days))
    boundaries = SplitBoundaries.from_end(
        datetime.combine(end, time(), timezone.utc), settings.validation_days, settings.test_days,
    )
    events = _events(dataset)
    catalog = _catalog(dataset)
    if len(catalog) != raw["catalog_products"]:
        raise ValueError("catalog size mismatch")
    histories = {item: CompletedHistory() for item in catalog}
    counts, lead_counts, type_counts, nulls = Counter(), Counter(), Counter(), Counter()
    observed_groups = produced_groups = 0
    known_comparisons = known_events = 0
    minima = {}
    maxima = {}
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".features-", dir=output.parent))
    try:
        with ExitStack() as stack:
            feature_writer = open_writer(stack, staging / "features.csv.gz", FeatureRow)
            label_writer = open_writer(stack, staging / "labels.csv.gz", LabelRow)
            for product, stay, snapshots in _groups(dataset, leads):
                if product not in catalog or not start <= stay < end:
                    raise ValueError("unknown product or service date outside manifest")
                item = catalog[product]
                history = histories[product]
                if len(history.times) and stay != history.times[-1].date() + timedelta(days=1):
                    raise ValueError("non-contiguous product history")
                if not history.times and stay != start:
                    raise ValueError("missing initial product history")
                observed_groups += 1
                if stay >= target_start:
                    produced_groups += 1
                    for i, current in enumerate(snapshots[:-1]):
                        split = boundaries.assign(current.observed_at, snapshots[-1].observed_at)
                        # Feature builder receives a prefix; no outcome object or suffix.
                        feature = build_feature(
                            item, snapshots[:i+1], history, events.get(item.city, ()),
                            raw["settings"]["max_event_multiplier"], settings, split,
                        )
                        label = build_label(current, snapshots[i+1:], split)
                        if feature.row_id != label.row_id or feature.split != label.split:
                            raise ValueError("feature/label alignment mismatch")
                        dump(feature_writer, feature)
                        dump(label_writer, label)
                        counts[split] += 1
                        lead_counts[str(feature.lead_days)] += 1
                        type_counts[feature.product_type] += 1
                        known_comparisons += int(feature.comparison_available)
                        known_events += int(feature.known_event_count > 0)
                        for column in MODEL_COLUMNS:
                            value = getattr(feature, column)
                            if value is None:
                                nulls[column] += 1
                            elif column in NUMERIC_COLUMNS:
                                n = float(value)
                                minima[column] = min(n, minima.get(column, n))
                                maxima[column] = max(n, maxima.get(column, n))
                    # No future target can enter history before its service-date availability;
                    # historical lookup uses strictly earlier observation times at every cutoff.
                history.append_completed(snapshots)
        expected_groups = raw["catalog_products"] * raw["service_days"]
        expected_rows = produced_groups * (len(leads) - 1)
        if observed_groups != expected_groups or sum(counts.values()) != expected_rows:
            raise ValueError("feature coverage mismatch")
        if limit_days is None and any(not counts[s] for s in ("train","validation","test")):
            raise ValueError("full dataset has empty split; expand history or adjust windows")
        manifest = {
            "status": "completed", "schema_version": 1, "provenance": "synthetic_not_tbo",
            "dataset_id": verified["dataset_id"], "config_hash": config.fingerprint,
            "feature_settings": settings.model_dump(mode="json"), "currency": raw["currency"],
            "service_start": target_start.isoformat(), "service_end_exclusive": end.isoformat(),
            "split_boundaries": {
                "validation_start": boundaries.validation_start.isoformat(),
                "test_start": boundaries.test_start.isoformat(),
                "end_exclusive": boundaries.end_exclusive.isoformat(),
                "rule": "cutoff assigns split; label maturity strictly before next boundary",
            },
            "preview_only": limit_days is not None,
            "market_product_service_groups": observed_groups, "rows": expected_rows,
            "feature_count": len(MODEL_COLUMNS),
            "metadata_columns": list(METADATA_COLUMNS), "model_columns": list(MODEL_COLUMNS),
            "numeric_columns": list(NUMERIC_COLUMNS), "categorical_columns": list(CATEGORICAL_COLUMNS),
            "target_columns": list(TARGET_COLUMNS),
            "counts_by_split": {name: counts[name] for name in ("train","validation","test","purged")},
            "counts_by_lead": dict(sorted(lead_counts.items())),
            "counts_by_type": dict(sorted(type_counts.items())),
            "prior_year_available_rows": known_comparisons,
            "known_event_rows": known_events,
            "missing_value_counts": {col: nulls[col] for col in MODEL_COLUMNS},
            "numeric_ranges": {col: {"min": minima[col], "max": maxima[col]}
                               for col in NUMERIC_COLUMNS if col in minima},
            "notes": [
                "Features from only observed prefixes, prior completed history and announced events.",
                "Labels are observable post-cutoff proxies, not true uncensored demand.",
                "Oracle rows never opened as inputs. Missing data is kept blank, not invented.",
                "Missing event confidence is not imputed. No model training or ML accuracy yet.",
                "Exclude purged rows and metadata columns from fitting; fit transforms on training only.",
            ],
            "files": {name: {"sha256": hash_file(staging/name), "bytes": (staging/name).stat().st_size}
                      for name in ("features.csv.gz", "labels.csv.gz")},
        }
        manifest["feature_set_id"] = json_digest(manifest)
        (staging/"feature_manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True)+"\n", encoding="utf-8",
        )
        staging.rename(output)
        return manifest
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def verify_features(output: Path, *, deep: bool = False) -> dict:
    manifest = json.loads((output/"feature_manifest.json").read_text(encoding="utf-8"))
    ident = manifest.pop("feature_set_id")
    if json_digest(manifest) != ident:
        raise ValueError("feature manifest fingerprint mismatch")
    if set(manifest["files"]) != {"features.csv.gz", "labels.csv.gz"}:
        raise ValueError("invalid feature artifact file set")
    for name, info in manifest["files"].items():
        path = output/name
        if path.stat().st_size != info["bytes"] or hash_file(path) != info["sha256"]:
            raise ValueError(f"feature artifact integrity mismatch: {name}")
    result = {"status": "verified", "feature_set_id": ident, "files": len(manifest["files"]),
              "rows": manifest["rows"], "deep_verified": False}
    if deep:
        bounds = manifest["split_boundaries"]
        boundaries = SplitBoundaries(
            datetime.fromisoformat(bounds["validation_start"]),
            datetime.fromisoformat(bounds["test_start"]),
            datetime.fromisoformat(bounds["end_exclusive"]),
        )
        if manifest["model_columns"] != list(MODEL_COLUMNS) or (
            manifest["target_columns"] != list(TARGET_COLUMNS)
        ):
            raise ValueError("model input or target schema mismatch")
        counts = Counter()
        seen = set()
        with gzip.open(output/"features.csv.gz", "rt", encoding="utf-8", newline="") as a, (
            gzip.open(output/"labels.csv.gz", "rt", encoding="utf-8", newline="")
        ) as b:
            features, labels = csv.DictReader(a), csv.DictReader(b)
            if features.fieldnames != list(FeatureRow.model_fields) or (
                labels.fieldnames != list(LabelRow.model_fields)
            ):
                raise ValueError("feature or label CSV schema mismatch")
            for feature, label in itertools.zip_longest(features, labels):
                if feature is None or label is None:
                    raise ValueError("unpaired feature or label")
                key = feature["row_id"]
                if key in seen or any(feature[k] != label[k] for k in (
                    "row_id", "product_id", "service_date", "observed_at", "split",
                )):
                    raise ValueError("duplicated or misaligned feature/label")
                seen.add(key)
                cutoff = datetime.fromisoformat(feature["observed_at"])
                final_at = datetime.fromisoformat(label["label_available_at"])
                if boundaries.assign(cutoff, final_at) != feature["split"]:
                    raise ValueError("temporal split mismatch")
                if int(feature["lead_days"]) <= 0 or final_at.date().isoformat() != (
                    feature["service_date"]
                ):
                    raise ValueError("ineligible checkpoint or label date mismatch")
                counts[feature["split"]] += 1
        if len(seen) != manifest["rows"] or any(
            counts[key] != value for key, value in manifest["counts_by_split"].items()
        ):
            raise ValueError("feature row count or split mismatch")
        result["deep_verified"] = True
        result["counts_by_split"] = dict(counts)
    return result
