"""Ordered offline replay; excludes restricted oracle data and bounds memory via SQLite."""

from collections.abc import Iterator
import csv
from datetime import datetime
import gzip
import json
from pathlib import Path
import sqlite3
import tempfile


def replay_stream(
    dataset: Path, *, since: datetime | None = None, until: datetime | None = None,
    limit: int | None = None,
) -> Iterator[dict]:
    if limit is not None and limit <= 0:
        raise ValueError("limit must be positive")
    if any(d is not None and d.utcoffset() is None for d in (since, until)):
        raise ValueError("replay bounds must be timezone-aware")
    if since and until and since >= until:
        raise ValueError("since must precede until")
    sources = (
        ("events.csv.gz", "known_at", "event"),
        ("booking_records.csv.gz", "booking_ts", "booking"),
        ("market_observations.csv.gz", "observed_at", "market"),
    )
    with tempfile.TemporaryDirectory(prefix="procure-replay-") as tmp:
        db = sqlite3.connect(Path(tmp) / "replay.sqlite")
        try:
            db.execute("CREATE TABLE replay (ts REAL, priority INTEGER, seq INTEGER, payload TEXT)")
            seq = 0
            for name, field, kind in sources:
                with gzip.open(dataset / name, "rt", encoding="utf-8", newline="") as stream:
                    batch = []
                    for row in csv.DictReader(stream):
                        timestamp = datetime.fromisoformat(row[field])
                        if (since and timestamp < since) or (until and timestamp >= until):
                            continue
                        cancelled = kind == "booking" and row["cancelled"].lower() == "true"
                        event_type = "cancellation" if cancelled else kind
                        priority = {"event": 0, "cancellation": 1, "booking": 2, "market": 3}[
                            event_type
                        ]
                        payload = json.dumps({
                            "event_type": event_type,
                            "timestamp": timestamp.isoformat(), "record": row,
                        }, separators=(",", ":"))
                        batch.append((timestamp.timestamp(), priority, seq, payload))
                        seq += 1
                        if len(batch) >= 1000:
                            db.executemany("INSERT INTO replay VALUES (?, ?, ?, ?)", batch)
                            batch.clear()
                    db.executemany("INSERT INTO replay VALUES (?, ?, ?, ?)", batch)
            db.commit()
            query = "SELECT payload FROM replay ORDER BY ts, priority, seq"
            params = ()
            if limit is not None:
                query += " LIMIT ?"
                params = (limit,)
            for (payload,) in db.execute(query, params):
                yield json.loads(payload)
        finally:
            db.close()
