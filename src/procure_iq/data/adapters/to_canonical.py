"""CSV schema normalization helpers; no fabricated dates or identities for source data."""

import csv
import gzip
from pathlib import Path
from collections.abc import Iterator


def normalized_key(key: str) -> str:
    return "".join(ch.lower() for ch in key if ch.isalnum())


def source_rows(path: str | Path) -> Iterator[tuple[int, dict[str, str]]]:
    p = Path(path)
    opener = gzip.open if p.suffix.lower() == ".gz" else open
    with opener(p, "rt", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError("missing CSV headers")
        normalized = [normalized_key(k) for k in reader.fieldnames]
        if len(set(normalized)) != len(normalized):
            raise ValueError("ambiguous normalized CSV headers")
        for line, row in enumerate(reader, 2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"malformed CSV row {line}")
            yield line, {normalized_key(k): v.strip() for k, v in row.items()}


def required(row: dict[str, str], key: str) -> str:
    value = row.get(normalized_key(key), "")
    if not value:
        raise ValueError(f"missing field: {key}")
    return value
