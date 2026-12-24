"""Read-only V2 calendar status and review windows, never a demand signal."""
import calendar
import csv
from datetime import date, timedelta
from hashlib import sha256
import io
import json
from pathlib import Path

from .ledger import LedgerError

HORIZONS = {"weekly":7,"monthly":1,"quarterly":3,"yearly":12}


def range_end(as_of, horizon):
    if horizon == "weekly":
        return as_of+timedelta(days=7)
    year, month = divmod(as_of.year*12+as_of.month-1+HORIZONS[horizon],12)
    return date(year,month+1,min(as_of.day,calendar.monthrange(year,month+1)[1]))


class CalendarReview:
    def __init__(self, root: Path):
        self.root = root

    def _load(self):
        try:
            m = json.loads((self.root/"manifest.json").read_bytes())
            if m["schema_version"] != 1:
                raise ValueError()
            tables = {}
            for name in ("event_calendar.csv","sources.csv","city_month_seasonality.csv"):
                path = self.root/name
                if path.stat().st_size > 4_000_000:
                    raise ValueError()
                raw = path.read_bytes()
                if sha256(raw).hexdigest() != m["sha256"][name]:
                    raise ValueError()
                tables[name]=list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))
                if len(tables[name]) != m["counts"][name]:
                    raise ValueError()
            return m,tables
        except (ValueError,KeyError,TypeError,OSError,UnicodeError):
            raise LedgerError(503,"Calendar snapshot missing or failed verification.") from None

    def review(self, as_of, horizon="monthly", city="all"):
        end=range_end(as_of,horizon)
        base={"as_of":as_of.isoformat(),"end_exclusive":end.isoformat(),"horizon":horizon,
              "forecast_generated":False,"execution_authorized":False}
        try:
            manifest,tables=self._load()
        except LedgerError:
            return base|{"available":False,"message":"Calendar unavailable or failed verification.",
                         "events":[],"seasonality":[]}
        if date.fromisoformat(manifest["as_of"])>as_of:
            return base|{"available":False,"message":"Snapshot was not known at this date.",
                         "events":[],"seasonality":[]}
        sources={s["source_id"]:s for s in tables["sources.csv"]}
        events={}
        for row in tables["event_calendar.csv"]:
            if (date.fromisoformat(row["known_at"])>as_of or
                date.fromisoformat(row["start_date"])>=end or
                date.fromisoformat(row["end_date"])<as_of or
                (city!="all" and row["city"]!=city)):
                continue
            key=(row["event_key"],row["start_date"],row["end_date"],row["date_status"])
            if row["geography_scope"]!="national_calendar":
                key+= (row["city"],)
            if key not in events:
                source=sources[row["source_id"]]
                events[key]={"event":row["event"],"city":row["city"],"markets":[],
                    "start_date":row["start_date"],"end_date":row["end_date"],
                    "date_status":row["date_status"],"precision":row["precision"],
                    "scope":row["geography_scope"],"source":source["publisher"],
                    "source_url":source["url"],"demand_impact":"unknown"}
            events[key]["markets"].append(row["city"])
        rows=list(events.values())
        for item in rows:
            if len(item["markets"])>1:
                item["city"]="All selected markets"
        rows.sort(key=lambda r:(r["start_date"],r["precision"]!="day",r["event"]))
        months=set()
        cursor=as_of.replace(day=1)
        while cursor<end:
            months.add(cursor.month)
            year,m=divmod(cursor.year*12+cursor.month,12)
            cursor=date(year,m+1,1)
        recommended={}
        for row in tables["city_month_seasonality.csv"]:
            if row["visit_guidance"]=="recommended_window" and date.fromisoformat(row["known_at"])<=as_of:
                recommended.setdefault(row["city"],[]).append(int(row["month"]))
        seasons=[r|{"recommended_months":sorted(recommended.get(r["city"],[])),
                     "guidance_source":sources[r["guidance_source_id"]]["publisher"],
                     "guidance_url":sources[r["guidance_source_id"]]["url"],
                     "guidance_note":sources[r["guidance_source_id"]]["note"]} for r in tables["city_month_seasonality.csv"]
                 if int(r["month"]) in months and (city=="all" or r["city"]==city)
                 and date.fromisoformat(r["known_at"])<=as_of]
        return base|{"available":True,"snapshot_date":manifest["as_of"],
                     "coverage_warning":end>date(2029,1,1),
                     "total_events":len(rows),"events":rows,"seasonality":seasons,
                     "message":"Curated schedules and historical travel context; no forecast or live-event completeness claim."}
