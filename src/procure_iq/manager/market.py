"""Verified monthly travel proxies; never a TBO bookings or price forecast."""
from calendar import monthrange
from collections import defaultdict
import csv
from datetime import date
from hashlib import sha256
import io
import json
from statistics import mean

from .calendar import range_end
from .ledger import CITIES, LedgerError

FILES = ("cities.csv", "city_month_seasonality.csv", "route_month_seasonality.csv",
         "airport_monthly_observations.csv", "route_monthly_observations.csv",
         "event_calendar.csv", "sources.csv")


def load_market(root, today):
    try:
        raw = (root/"manifest.json").read_bytes()
        manifest = json.loads(raw)
        if manifest["schema_version"] != 1 or date.fromisoformat(manifest["as_of"]) > today:
            raise ValueError()
        tables = {}
        for name in FILES:
            path = root/name
            if path.stat().st_size > 5_000_000:
                raise ValueError()
            data = path.read_bytes()
            if sha256(data).hexdigest() != manifest["sha256"][name]:
                raise ValueError()
            tables[name] = list(csv.DictReader(io.StringIO(data.decode("utf-8"))))
            if len(tables[name]) != manifest["counts"][name]:
                raise ValueError()
        if {r["city"] for r in tables["cities.csv"]} != set(CITIES):
            raise ValueError()
        return sha256(raw).hexdigest(), manifest["as_of"], tables
    except (KeyError, TypeError, ValueError, OSError, UnicodeError):
        raise LedgerError(503, "Market data unavailable or failed verification.") from None


def month_windows(today, end):
    cursor = today.replace(day=1)
    while cursor < end:
        next_month = date(cursor.year+(cursor.month==12), cursor.month%12+1, 1)
        yield max(cursor,today), min(next_month,end)
        cursor = next_month


def evaluate(tables):
    """Retrospective 2024–25 seasonal mean vs nonseasonal mean, Jan–Oct 2026.
    Compare daily volumes on identical airport or directed airport-pair scopes;
    incomplete months/new unobserved routes are excluded. Not a real-time backtest.
    """
    result = {}
    for key, file, id_fields, value in [
        ("airport_arrivals","airport_monthly_observations.csv",("airport_iata",),"arrivals"),
        ("directed_route_passengers","route_monthly_observations.csv",("origin_iata","destination_iata"),"passengers"),
    ]:
        train, test = defaultdict(dict), []
        for r in tables[file]:
            year,month=map(int,r["period"].split("-"))
            if r["reporting_status"]!="complete":
                continue
            scope=tuple(r[k] for k in id_fields)
            daily=int(r[value])/monthrange(year,month)[1]
            if year in (2024,2025):
                train[scope][year,month]=daily
            elif year==2026 and month<=10:
                test.append((scope,month,daily))
        count=0; total=season_err=flat_err=0.0
        for scope,month,actual in test:
            hist=train[scope]
            if len(hist)!=24:
                continue
            seasonal=mean(hist[y,month] for y in (2024,2025))
            flat=mean(hist.values())
            count+=1; total+=actual
            season_err+=abs(actual-seasonal); flat_err+=abs(actual-flat)
        result[key]={"test_rows":count,"seasonal_wape_pct":round(100*season_err/total,2) if total else None,
                     "flat_wape_pct":round(100*flat_err/total,2) if total else None}
    return result


def signal_context(root, today, horizon, city="all"):
    digest,snapshot,tables=load_market(root,today)
    end=range_end(today,horizon)
    months=[(a.month,(b-a).days) for a,b in month_windows(today,end)]
    weight=sum(n for _,n in months)
    city_idx={(r["city"],int(r["month"])):float(r["domestic_air_arrival_index"])
              for r in tables["city_month_seasonality.csv"] if r["domestic_air_arrival_index"]}
    route_idx=defaultdict(dict)
    route_volume=defaultdict(dict)
    # Airport-pair indices must not be simply averaged. Combine comparable daily
    # passenger series using their monthly baseline volumes.
    for r in tables["route_month_seasonality.csv"]:
        key=(r["origin_city"],r["destination_city"])
        month=int(r["month"])
        daily=float(r["mean_daily_passengers"]); idx=float(r["route_passenger_index"])
        if idx<=0 or daily<0: continue
        prev=route_idx[key].get(month,(0.0,0.0))
        route_idx[key][month]=(prev[0]+daily,prev[1]+daily*100/idx)
    for key, monthly in route_idx.items():
        route_volume[key]={m:(round(100*a/b,2),a) for m,(a,b) in monthly.items() if b>0}
    markers=[]
    for r in tables["cities.csv"]:
        c=r["city"]; values=[(city_idx.get((c,m)),n) for m,n in months]
        idx=round(sum(v*n for v,n in values)/weight,2) if all(v is not None for v,_ in values) else None
        peak=max(((city_idx[c,m],m) for m,_ in months if (c,m) in city_idx),default=(None,None))
        markers.append({"city":c,"latitude":float(r["latitude"]),"longitude":float(r["longitude"]),
                        "arrival_index":idx,"peak_index":peak[0],"peak_month":peak[1]})
    routes=[]
    for (origin,destination),monthly in route_volume.items():
        if city!="all" and city!=destination: continue
        if not all(m in monthly for m,_ in months): continue
        idx=round(sum(monthly[m][0]*n for m,n in months)/weight,2)
        vol=round(sum(monthly[m][1]*n for m,n in months)/weight,1)
        peak_month=max((m for m,_ in months),key=lambda m:monthly[m][0])
        peak=monthly[peak_month][0]
        routes.append({"origin":origin,"destination":destination,"index":idx,"peak_index":peak,
                       "peak_month":peak_month,"mean_daily_passengers":vol,"elevated":peak>=110})
    routes.sort(key=lambda r:(-r["peak_index"],-r["mean_daily_passengers"],r["origin"],r["destination"]))
    return {"dataset_hash":digest,"snapshot_date":snapshot,"as_of":today.isoformat(),
            "end_exclusive":end.isoformat(),"horizon":horizon,"city":city,"markers":markers,
            "routes":routes,"elevated_threshold":110,"validation":evaluate(tables),
            "proxy_type":"2024–25 comparable monthly domestic passenger seasonality",
            "commercial_forecast_validated":False,"execution_authorized":False}, city_idx, route_volume
