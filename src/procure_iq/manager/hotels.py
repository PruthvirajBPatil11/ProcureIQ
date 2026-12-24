"""Preselected named properties. No provider connection or commercial quote."""
from collections import Counter
import csv
from datetime import date
from hashlib import sha256
import io
import json
from urllib.parse import urlsplit

from .ledger import CITIES, LedgerError

FIELDS = ("hotel_id","city","hotel_name","locality","source_url","source_checked_on")
HOSTS = {"www.lemontreehotels.com","blog.lemontreehotels.com","www.gingerhotels.com",
         "www.tajhotels.com","all.accor.com","www.marriott.com"}
PROVENANCE = "Real property identity; simulated, unconnected procurement offer."


def load_hotels(root):
    try:
        raw=(root/"hotels.csv").read_bytes()
        manifest=json.loads((root/"manifest.json").read_bytes())
        h=sha256(raw).hexdigest()
        if len(raw)>100_000 or manifest["schema_version"]!=1 or manifest["sha256"]!=h:
            raise ValueError()
        reader=csv.DictReader(io.StringIO(raw.decode("utf-8")))
        if tuple(reader.fieldnames or ())!=FIELDS:raise ValueError()
        rows=list(reader)
        if len(rows)!=45 or manifest["count"]!=45 or Counter(r["city"] for r in rows)!=Counter({c:3 for c in CITIES}):
            raise ValueError()
        if len({r["hotel_id"] for r in rows})!=45 or len({r["hotel_name"] for r in rows})!=45:
            raise ValueError()
        for r in rows:
            url=urlsplit(r["source_url"])
            if not all(r[k] and len(r[k])<=250 for k in FIELDS) or len(r["hotel_name"])>100:
                raise ValueError()
            if url.scheme!="https" or url.netloc not in HOSTS or url.username or url.password:
                raise ValueError()
            if r["hotel_id"] not in {f'{r["city"].lower()}-{i:02d}' for i in range(1,4)}:
                raise ValueError()
            date.fromisoformat(r["source_checked_on"])
        return h,rows
    except (OSError,KeyError,TypeError,ValueError,UnicodeError):
        raise LedgerError(503,"Hotel catalog missing or failed verification.") from None
