"""Reproducible India calendar and observed travel proxy data (stdlib only).

Run from any working directory: python scripts/market_calendar.py verify
"""
from __future__ import annotations

import argparse
import calendar
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from statistics import mean

DEFAULT = Path(__file__).resolve().parents[1] / "datasets/india_market_calendar/v1"
HORIZONS = {"weekly": 0, "monthly": 1, "quarterly": 3, "yearly": 12}
STATUSES = {
    "fixed_date_rule", "official_holiday_calendar", "published_schedule",
    "tentative_schedule", "moon_dependent_calendar", "recurring_window",
}
OUTPUT_NAMES = (
    "sources.csv", "cities.csv", "event_calendar.csv", "city_month_seasonality.csv",
    "airport_monthly_observations.csv", "route_monthly_observations.csv",
    "route_month_seasonality.csv",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def csv_bytes(rows):
    require(bool(rows), "Empty generated table")
    f = io.StringIO(newline="")
    writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return f.getvalue().encode("utf-8")


def add_months(day, months):
    year, month0 = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, month0 + 1, min(day.day, calendar.monthrange(year, month0 + 1)[1]))


def horizon_end(as_of, horizon):
    require(horizon in HORIZONS, "Unknown horizon")
    return as_of + timedelta(days=7) if horizon == "weekly" else add_months(as_of, HORIZONS[horizon])


def calendar_rows(seed):
    known_at = seed["known_at"]
    date.fromisoformat(known_at)
    sources = seed["sources"]
    require(all(v["url"].startswith("https://") for v in sources.values()), "Invalid source URL")
    cities = {c["city"]: c for c in seed["cities"]}
    require(len(cities) == len(seed["cities"]) == 15, "Expected exactly 15 markets")
    year_start, year_end = seed["year_start"], seed["year_end"]
    require((year_start, year_end) == (2024, 2028), "Unexpected coverage")
    events, ids = [], set()
    for e in seed["events"]:
        require(e["source"] in sources and (not e["local_source"] or e["local_source"] in sources),
                f"Unknown event source: {e['key']}")
        require(set(e["cities"]) <= cities.keys(), f"Unknown city for {e['key']}")
        for year in range(year_start, year_end + 1):
            exact = e["exact"].get(str(year))
            if exact:
                start, end = date.fromisoformat(exact["start"]), date.fromisoformat(exact["end"])
                status, src = exact["status"], exact["source"]
                precision = "day"
            elif e["fixed"]:
                start = end = date.fromisoformat(f"{year}-{e['fixed']}")
                status, src, precision = "fixed_date_rule", e["source"], "day"
            elif e["window"]:
                m1, m2 = e["window"]
                start = date(year, m1, 1)
                ey = year + int(m2 < m1)
                end = date(ey, m2, calendar.monthrange(ey, m2)[1])
                status, src, precision = "recurring_window", e["source"], "month_window"
            else:
                continue
            require(start.year == year and start <= end, f"Invalid date range: {e['key']}")
            require(src in sources and status in STATUSES, f"Invalid evidence: {e['key']}")
            require((status == "recurring_window") == (precision == "month_window"), "Precision mismatch")
            for city in e["cities"]:
                row_id = f"{year}:{e['key']}:{city.lower()}"
                require(row_id not in ids, f"Duplicate event: {row_id}")
                ids.add(row_id)
                events.append(dict(event_id=row_id, event_key=e["key"], event=e["name"],
                                   city=city, category=e["category"], start_date=start.isoformat(),
                                   end_date=end.isoformat(), precision=precision, date_status=status,
                                   geography_scope=e["scope"], source_id=src,
                                   local_relevance_source_id=e["local_source"],
                                   known_at=known_at, demand_impact="unknown", notes=e["note"]))
    return sorted(events, key=lambda r: (r["start_date"], r["city"], r["event_key"]))


def observations(root, seed):
    known_at = seed["known_at"]
    lookup = {}
    for c in seed["cities"]:
        for airport in c["airports"]:
            require(airport not in lookup, "Airport mapped twice")
            lookup[airport] = c["city"]
    status = {(r["dataset"], r["period"]): r for r in read_csv(root/"upstream/reporting_status_subset.csv")}
    def info(r, dataset):
        period = f"{int(r['year']):04d}-{int(r['month']):02d}"
        require(period[:4] in {"2024", "2025", "2026"}, "Outside observation period")
        require(date.fromisoformat(period + "-01") <= date.fromisoformat(known_at), "Future observations")
        coverage = status.get((dataset, period), {})
        return period, coverage.get("status", "unknown"), coverage.get("reason", "")

    airports = []
    keys = set()
    for r in read_csv(root/"upstream/airport_monthly_subset.csv"):
        if int(r["year"]) < 2024:
            continue
        if r["iata"] not in lookup:
            continue
        period, completeness, reason = info(r, "airport_monthly")
        key = (period, r["iata"])
        require(key not in keys, f"Duplicate airport month: {key}")
        keys.add(key)
        passengers, arrivals, departures = [int(r[x]) for x in ("passengers","arrivals","departures")]
        require(min(passengers, arrivals, departures) >= 0 and passengers == arrivals + departures,
                f"Invalid counts: {key}")
        airports.append(dict(period=period, city=lookup[r["iata"]], airport_iata=r["iata"],
                             arrivals=arrivals, departures=departures, passenger_movements=passengers,
                             reporting_status=completeness, reporting_note=reason,
                             source_id="dgca_airport", known_at=known_at))
    routes, keys = [], set()
    for r in read_csv(root/"upstream/route_monthly_subset.csv"):
        origin, destination = r["origin_iata"], r["destination_iata"]
        if origin not in lookup or destination not in lookup:
            continue
        period, completeness, reason = info(r, "domestic_route_monthly")
        key = (period, origin, destination)
        require(key not in keys and origin != destination, f"Invalid route key: {key}")
        keys.add(key)
        passengers = int(r["passengers"])
        require(passengers >= 0, "Negative route passenger count")
        routes.append(dict(period=period, origin_city=lookup[origin], destination_city=lookup[destination],
                           origin_iata=origin, destination_iata=destination, passengers=passengers,
                           reporting_status=completeness, reporting_note=reason,
                           source_id="dgca_route", known_at=known_at))
    require(len(airports) > 0 and len(routes) > 0, "Missing observed proxy data")
    return sorted(airports, key=lambda r:(r["period"],r["airport_iata"])), sorted(
        routes, key=lambda r:(r["period"],r["origin_iata"],r["destination_iata"]))


def seasonality(seed, observations):
    # Use a constant airport set for 2024 and 2025; NMI is a new gateway and
    # can't be treated as a missing-zero prior to opening. Goa includes both.
    complete = {(r["period"],r["airport_iata"]):r for r in observations
                if r["reporting_status"] == "complete"}
    rows = []
    for c in seed["cities"]:
        fixed = [a for a in c["airports"] if all((f"{y}-{m:02}",a) in complete
                for y in (2024,2025) for m in range(1,13))]
        index_values = defaultdict(list)
        arrivals_values = defaultdict(list)
        for year in (2024, 2025):
            if not fixed:
                continue
            vals = {m: sum(complete[(f"{year}-{m:02}",a)]["arrivals"] for a in fixed)
                    / calendar.monthrange(year, m)[1] for m in range(1,13)}
            baseline = mean(vals.values())
            if baseline <= 0:
                continue
            for m,v in vals.items():
                index_values[m].append(100*v/baseline)
                arrivals_values[m].append(v)
        for month in range(1,13):
            require(c["season_source"] in seed["sources"], "Unknown season source")
            values = index_values[month]
            rows.append(dict(city=c["city"], month=month, month_name=calendar.month_name[month],
                visit_guidance=("recommended_window" if month in c["recommended_months"]
                                else "outside_documented_window"),
                guidance_scope=c["season_scope"], guidance_source_id=c["season_source"],
                domestic_air_arrival_index=(round(mean(values),2) if values else ""),
                mean_daily_domestic_arrivals=(round(mean(arrivals_values[month]),2) if values else ""),
                index_airports=";".join(fixed), baseline_years="2024;2025" if values else "",
                years_used=len(values), proxy_source_id="dgca_airport",
                tourism_visits="", hotel_room_demand="", known_at=seed["known_at"]))
    require(len(rows) == 180, "City/month coverage is incomplete")
    return rows


def route_seasonality(seed, observations):
    """Stable directed airport-pair baselines; missing is not zero."""
    groups = defaultdict(dict)
    for row in observations:
        if row["reporting_status"] == "complete" and row["period"][:4] in {"2024", "2025"}:
            if row["origin_city"] != row["destination_city"]:
                groups[(row["origin_iata"],row["destination_iata"])][row["period"]] = row
    rows = []
    expected = {f"{y}-{m:02}" for y in (2024,2025) for m in range(1,13)}
    for (origin,destination), series in sorted(groups.items()):
        if set(series) != expected:
            continue
        vals = defaultdict(list)
        absolute = defaultdict(list)
        for year in (2024,2025):
            daily = {m: series[f"{year}-{m:02}"]["passengers"] /
                        calendar.monthrange(year,m)[1] for m in range(1,13)}
            baseline = mean(daily.values())
            if baseline <= 0:
                break
            for m,v in daily.items():
                vals[m].append(100*v/baseline)
                absolute[m].append(v)
        if len(vals[1]) != 2:
            continue
        sample = series["2024-01"]
        for month in range(1,13):
            rows.append(dict(origin_city=sample["origin_city"], destination_city=sample["destination_city"],
                             origin_iata=origin,destination_iata=destination,month=month,
                             route_passenger_index=round(mean(vals[month]),2),
                             mean_daily_passengers=round(mean(absolute[month]),2),years_used=2,
                             baseline_years="2024;2025",source_id="dgca_route",known_at=seed["known_at"]))
    return rows


def build_tables(root):
    seed = json.loads((root/"seed.json").read_text(encoding="utf-8"))
    events = calendar_rows(seed)
    airports, routes = observations(root, seed)
    seasons = seasonality(seed, airports)
    sources = [dict(source_id=k, **v, retrieved_on=seed["known_at"]) for k,v in sorted(seed["sources"].items())]
    cities = [dict(city=c["city"], state=c["state"], latitude=c["latitude"], longitude=c["longitude"],
                   airport_iata=";".join(c["airports"]), location_scope="state_market_Panaji" if c["city"]=="Goa" else "market_center")
              for c in seed["cities"]]
    route_seasons = route_seasonality(seed, routes)
    tables = dict(zip(OUTPUT_NAMES,(sources,cities,events,seasons,airports,routes,route_seasons)))
    data = {name:csv_bytes(rows) for name,rows in tables.items()}
    inputs = [root/"seed.json", *sorted((root/"upstream").glob("*"))]
    manifest = dict(schema_version=1, as_of=seed["known_at"],
                    calendar_coverage="2024-2028", provenance="curated_public_calendar_and_dgca_derived_observations",
                    counts={n:len(rows) for n,rows in tables.items()},
                    date_status_counts=dict(sorted(Counter(r["date_status"] for r in events).items())),
                    sha256={**{n:hashlib.sha256(b).hexdigest() for n,b in data.items()},
                            **{str(p.relative_to(root)).replace("\\","/"):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}},
                    commercial_forecast_validated=False, execution_authorized=False)
    data["manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True)+"\n").encode()
    return data, manifest


def build(root):
    data, manifest = build_tables(root)
    for name, payload in data.items():
        tmp = root/(name+".tmp")
        tmp.write_bytes(payload)
        tmp.replace(root/name)
    return manifest


def verify(root):
    data, manifest = build_tables(root)
    for name,payload in data.items():
        require((root/name).is_file() and (root/name).read_bytes()==payload, f"Missing or mismatched {name}; review inputs and rebuild")
    return manifest


def preview(root, as_of, horizon, city=None, limit=12):
    require(limit >= 0, "Negative limit")
    end = horizon_end(as_of, horizon)  # end-exclusive
    verify(root)
    cities = {r["city"] for r in read_csv(root/"cities.csv")}
    require(city is None or city in cities, "Unknown city")
    event_rows = [r for r in read_csv(root/"event_calendar.csv")
        if date.fromisoformat(r["known_at"]) <= as_of and date.fromisoformat(r["start_date"]) < end
        and date.fromisoformat(r["end_date"]) >= as_of and (city is None or r["city"]==city)]
    # Do not turn month windows into an exact-date notification.
    for row in event_rows:
        row["notice_kind"] = ("verify_schedule" if row["precision"] != "day"
                              or row["date_status"] in {"tentative_schedule","moon_dependent_calendar"}
                              else "calendar_review")
    month_keys = set()
    cursor = date(as_of.year, as_of.month, 1)
    while cursor < end:
        month_keys.add(cursor.month)
        cursor = add_months(cursor, 1)
    season_rows = [r for r in read_csv(root/"city_month_seasonality.csv")
        if date.fromisoformat(r["known_at"]) <= as_of and int(r["month"]) in month_keys
        and (city is None or r["city"]==city)]
    route_rows = [r for r in read_csv(root/"route_month_seasonality.csv")
        if date.fromisoformat(r["known_at"]) <= as_of and int(r["month"]) in month_keys
        and (city is None or city in {r["origin_city"],r["destination_city"]})]
    route_rows.sort(key=lambda r: (-float(r["route_passenger_index"]), r["origin_iata"], r["destination_iata"], int(r["month"])))
    return dict(as_of=as_of.isoformat(), end_exclusive=end.isoformat(), horizon=horizon, city=city,
                status="calendar_review_only", forecast_generated=False, execution_authorized=False,
                events_total=len(event_rows), event_status_counts=dict(Counter(r["date_status"] for r in event_rows)),
                events=event_rows[:limit], seasonality_rows=len(season_rows), seasonality=season_rows[:limit],
                route_seasonality_rows=len(route_rows), route_seasonality=route_rows[:limit],
                limitations=["Curated calendar is not exhaustive.", "Air passenger movements are not TBO sales or hotel demand.",
                             "No inventory quantity is recommended by this data-only command."])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=DEFAULT)
    subs=parser.add_subparsers(dest="command",required=True)
    subs.add_parser("build")
    subs.add_parser("verify")
    p=subs.add_parser("preview")
    p.add_argument("--as-of",type=date.fromisoformat,required=True)
    p.add_argument("--horizon",choices=HORIZONS,required=True)
    p.add_argument("--city")
    p.add_argument("--limit",type=int,default=12)
    args=parser.parse_args()
    try:
        if args.command=="preview":
            result=preview(args.root,args.as_of,args.horizon,args.city,args.limit)
        else:
            result={"status":"verified" if args.command=="verify" else "built",
                    **(verify(args.root) if args.command=="verify" else build(args.root))}
        print(json.dumps(result,indent=2,ensure_ascii=False))
    except (ValueError,KeyError,OSError) as exc:
        parser.exit(1,f"market calendar error: {exc}\n")


if __name__ == "__main__":
    main()
