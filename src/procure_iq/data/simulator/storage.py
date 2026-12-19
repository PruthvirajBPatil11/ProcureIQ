"""Atomic dataset publishing with deterministic compressed CSV and checksummed manifest."""

import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
from contextlib import ExitStack
from datetime import timedelta, time, timezone, datetime

import numpy as np

from procure_iq.core.config import AppConfig
from procure_iq.data.contracts import (
    BookingRecord, ContractTerms, InventoryItem, MarketEvent, MarketObservation, OracleOutcome,
)
from procure_iq.data.quality import QualityAccumulator
from procure_iq.data.simulator.contracts import supplier_terms
from procure_iq.data.simulator.events import event_catalogue
from procure_iq.data.simulator.settings import SimulatorSettings
from procure_iq.data.simulator.world import catalog, checkpoints, history_start
from procure_iq.data.sources.priors import Calibration, hash_file, effective_settings


def json_digest(value: dict) -> str:
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":")
    ).encode()).hexdigest()


def open_writer(stack: ExitStack, path: Path, model):
    raw = stack.enter_context(path.open("wb"))
    compressed = stack.enter_context(gzip.GzipFile(
        fileobj=raw, mode="wb", filename="", mtime=0,
    ))
    text = stack.enter_context(io.TextIOWrapper(compressed, encoding="utf-8", newline=""))
    writer = csv.DictWriter(text, fieldnames=list(model.model_fields), lineterminator="\n")
    writer.writeheader()
    return writer


def dump(writer, row):
    writer.writerow(row.model_dump(mode="json"))


def generate_world(
    config: AppConfig, settings: SimulatorSettings, output: Path,
    *, limit_days: int | None = None, calibration: Calibration | None = None,
) -> dict:
    if config.data.source != "synthetic_v1":
        raise ValueError("world generator only supports synthetic_v1")
    if limit_days is not None and limit_days < 1:
        raise ValueError("limit_days must be positive")
    if output.exists():
        raise FileExistsError(f"output already exists: {output}; choose a new directory")
    configured_settings = settings
    settings = effective_settings(settings, calibration)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".world-", dir=output.parent))
    try:
        items = catalog(config, settings)
        start = history_start(settings.as_of, config.data.history_months)
        if limit_days is not None:
            start = max(start, settings.as_of - timedelta(days=limit_days))
        events = event_catalogue(start, settings.as_of, settings)
        # Write event announcements known no later than the historical cutoff.
        cutoff = datetime.combine(settings.as_of, time(), timezone.utc)
        events = tuple(e for e in events if e.known_at < cutoff)
        quality = QualityAccumulator({item.product_id: item for item in items})
        schemas = {
            "catalog.csv.gz": InventoryItem,
            "supplier_terms.csv.gz": ContractTerms,
            "events.csv.gz": MarketEvent,
            "market_observations.csv.gz": MarketObservation,
            "booking_records.csv.gz": BookingRecord,
            "oracle_outcomes.csv.gz": OracleOutcome,
        }
        with ExitStack() as stack:
            writers = {
                name: open_writer(stack, temp / name, model) for name, model in schemas.items()
            }
            for item in items:
                dump(writers["catalog.csv.gz"], item)
            for terms in supplier_terms(items, config, settings):
                dump(writers["supplier_terms.csv.gz"], terms)
            for event in events:
                dump(writers["events.csv.gz"], event)
            for cp in checkpoints(config, settings, limit_days=limit_days, calibration=calibration):
                quality.observe(cp)
                dump(writers["market_observations.csv.gz"], cp.observable)
                for record in cp.bookings:
                    dump(writers["booking_records.csv.gz"], record)
                dump(writers["oracle_outcomes.csv.gz"], cp.oracle)
        report = quality.report()
        counts = report["counts"]
        expected = len(items) * (settings.as_of - start).days * len(settings.lead_days)
        if counts.get("market_observations") != expected:
            raise ValueError("incomplete history")
        if counts.get("booked_units", 0) - counts.get("cancelled_units", 0) != (
            counts.get("final_confirmed_units", 0)
        ):
            raise ValueError("aggregate inventory reconciliation failed")
        metadata = {
            "schema_version": 1, "provenance": "synthetic_not_tbo",
            "seed": config.data.seed, "numpy_version": np.__version__,
            "config_hash": config.fingerprint, "simulator_hash": json_digest(
                settings.model_dump(mode="json")
            ),
            "settings": settings.model_dump(mode="json"),
            "configured_settings": configured_settings.model_dump(mode="json"),
            "calibration": calibration.model_dump(mode="json") if calibration else None,
            "currency": config.budget.currency, "service_start": start.isoformat(),
            "service_end_exclusive": settings.as_of.isoformat(),
            "service_days": (settings.as_of - start).days, "catalog_products": len(items),
            "hotel_products": sum(i.product_type.value == "hotel" for i in items),
            "flight_products": sum(i.product_type.value == "flight" for i in items),
            "events": len(events), "quality": report,
            "files": {
                name: {"sha256": hash_file(temp / name), "bytes": (temp / name).stat().st_size}
                for name in schemas
            },
            "oracle_restriction": "oracle_outcomes.csv.gz is evaluation-only, not a feature source",
            "quote_only": "booking record price is checkpoint quote, not a cash/refund ledger",
        }
        metadata["dataset_id"] = json_digest(metadata)
        (temp / "manifest.json").write_text(
            json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        temp.rename(output)
        return metadata
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise


def verify_world(output: Path) -> dict:
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    identity = manifest.pop("dataset_id")
    if json_digest(manifest) != identity:
        raise ValueError("manifest fingerprint mismatch")
    for name, info in manifest["files"].items():
        if Path(name).name != name:
            raise ValueError("invalid manifest path")
        file = output / name
        if file.stat().st_size != info["bytes"] or hash_file(file) != info["sha256"]:
            raise ValueError(f"file integrity mismatch: {name}")
    return {"status": "verified", "dataset_id": identity, "files": len(manifest["files"])}
