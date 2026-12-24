"""Synthetic commercial history, traceable to daily service dates and observation checkpoints.

All demand, quotes, inventory, prices and search/booking activity are generated.
Public hotel identities and archival passenger/calendar features are contextual only.
"""
from __future__ import annotations

import csv
from collections import Counter
from contextlib import contextmanager
from datetime import date, timedelta
from hashlib import sha256
import gzip
import io
import json
from pathlib import Path
import random
import shutil
import tempfile

import numpy as np

from .hotels import load_hotels
from .ledger import CITIES
from .market import signal_context

VERSION = 1
PROVENANCE = "synthetic_commercial_history_not_tbo"
SEED = 20261223
LEADS = (365, 180, 90, 30, 7, 1, 0)
WEIGHTS = (.06, .10, .24, .32, .18, .10)
START = date(2024,1,1)
END = date(2026,10,31)
SOURCE_DATE = date(2026,12,20)
PRODUCT_FIELDS = ("product_id","product_type","origin","city","display_name","supplier_a","supplier_b","unit","provenance")
FIELDS = ("product_id","service_date","as_of_date","lead_days","interval_start_date","interval_days","split",
          "capacity_units","opening_confirmed","cancelled_interval","searches_interval","booking_requests_interval",
          "booked_interval","rejected_interval","confirmed_units","remaining_units","sold_out",
          "cumulative_searches","cumulative_booked","cumulative_cancelled","cumulative_rejected",
          "look_to_book_ratio","interval_retail_price_paise","retail_price_paise",
          "quote_a_cost_paise","quote_a_available_units","quote_b_cost_paise","quote_b_available_units",
          "local_event_known","national_event_known","estimated_window_known","provenance")
OUTCOME_FIELDS = ("product_id","service_date","label_available_date","split","capacity_units","total_searches",
                  "total_requested_units","total_booked","total_cancelled","final_confirmed","total_rejected",
                  "ever_sold_out","final_retail_price_paise","provenance")
EVENT_FIELDS = ("event_id","event_type","synthetic_timestamp","product_id","service_date","search_id","booking_id",
                "search_outcome","retail_price_paise","units","provenance")
FILES = ("products.csv","checkpoints.csv.gz","outcomes.csv.gz")


def digest(path):
    h=sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1<<20),b""):h.update(chunk)
    return h.hexdigest()


@contextmanager
def zipped_writer(path, fields):
    # Fixed gzip metadata for reproducibility on the same numeric stack.
    with path.open("wb") as f, gzip.GzipFile(fileobj=f,filename="",mode="wb",compresslevel=4,mtime=0) as g:
        with io.TextIOWrapper(g,encoding="utf-8",newline="") as t:
            w=csv.writer(t,lineterminator="\n"); w.writerow(fields); yield w


def split(day):
    return "train" if day<date(2026,1,1) else "validation" if day<date(2026,7,1) else "test"


def dates(start,end):
    for i in range((end-start).days+1):yield start+timedelta(days=i)


def event_index(rows):
    result={}
    for r in rows:
        start,end=map(date.fromisoformat,(r["start_date"],r["end_date"]))
        exact=r["precision"]=="day" and r["date_status"] in ("published_schedule","official_holiday_calendar","fixed_date_rule")
        k=1 if exact and r["geography_scope"]=="national_calendar" else 0 if exact else 2
        # Synthetic notice dates: not reconstructed actual historical publication times.
        notice=start-timedelta(days=(365 if k==1 else 90 if k==0 else 30))
        for day in dates(start,end):
            key=(r["city"],day)
            prior=result.setdefault(key,[None,None,None])
            prior[k]=notice if prior[k] is None else min(prior[k],notice)
    return result


def _flags(notices,day):
    return tuple(int(a is not None and a<=day) for a in notices)


def _products(ci,ri,hotels):
    lead_routes=set()
    for city in CITIES:
        for month in range(1,13):
            options=sorted([(o,v[month][1]) for (o,d),v in ri.items() if d==city and month in v],key=lambda x:(-x[1],x[0]))
            lead_routes.update((o,city) for o,_ in options[:2])
    products=[]
    for h in hotels:
        products.append((h["hotel_id"],"hotel","",h["city"],h["hotel_name"],"mock-hotel-a","mock-hotel-b","room-night",PROVENANCE))
    for origin,city in sorted(lead_routes):
        products.append((f"flight-{origin.lower()}-{city.lower()}","flight",origin,city,f"{origin} → {city}","mock-flight-a","mock-flight-b","seat",PROVENANCE))
    return sorted(products)


def _quote(rng,base,pressure,remaining,kind):
    # Indicative supplier prices stay visible when unavailable, quantity is zero.
    a=max(100,round(base*pressure*rng.uniform(.94,1.05)))
    b=max(100,round(base*pressure*rng.uniform(.93,1.10)))
    aa=min(remaining,int(rng.integers(7,26))) if remaining>=5 else 0
    bb=min(remaining,int(rng.integers(5,21))) if remaining>=5 else 0
    return a,aa,b,bb


def generate(root:Path,out:Path,start:date=START,end:date=END,seed:int=SEED):
    if not START<=start<=end<=END:raise ValueError("Service date range outside historical experiment")
    if out.exists():raise FileExistsError(f"Refusing to replace existing dataset: {out}")
    out.parent.mkdir(parents=True,exist_ok=True)
    from .market import load_market
    market=root/"datasets/india_market_calendar/v1"
    market_hash,market_as_of,tables=load_market(market,SOURCE_DATE)
    _,ci,ri=signal_context(market,SOURCE_DATE,"monthly")
    hotel_hash,hotels=load_hotels(root/"datasets/hotel_catalog/v1")
    products=_products(ci,ri,hotels)
    notices=event_index(tables["event_calendar.csv"])
    rng=np.random.default_rng(seed)
    counts=Counter(); totals=Counter()
    tmp=Path(tempfile.mkdtemp(prefix=".commercial-",dir=out.parent))
    try:
        with (tmp/"products.csv").open("w",encoding="utf-8",newline="") as f:
            w=csv.writer(f,lineterminator="\n");w.writerow(PRODUCT_FIELDS);w.writerows(products)
        params={p[0]:(int(rng.integers(2600,6201) if p[1]=="flight" else rng.integers(1800,4201))*100,
                      int(rng.integers(28,66) if p[1]=="flight" else rng.integers(22,55)),
                      float(rng.uniform(.82,1.18))) for p in products}
        with zipped_writer(tmp/"checkpoints.csv.gz",FIELDS) as cw,zipped_writer(tmp/"outcomes.csv.gz",OUTCOME_FIELDS) as ow:
            for service in dates(start,end):
                s=service.isoformat()
                shared={c:float(rng.lognormal(0,.16)) for c in CITIES}
                for product,kind,origin,city,*_ in products:
                    base,base_cap,size=params[product]
                    index=ri[origin,city].get(service.month,(100,0))[0] if kind=="flight" else ci[city,service.month]
                    # A historical static proxy is used to synthesize activity, not claimed as known at each historical cutoff.
                    seasonal=(index/100)**1.15
                    cap=max(8,round(base_cap*rng.uniform(.84,1.16)))
                    gross=(40 if kind=="flight" else 30)*size*seasonal*shared[city]*(1.13 if service.weekday()>=5 else 1)
                    known=notices.get((city,service),(None,None,None))
                    conf=cs=cb=cc=cr=0;ever=0;prev=None;previous_price=0;last_price=0
                    for j,lead in enumerate(LEADS):
                        observed=service-timedelta(days=lead); a=observed.isoformat()
                        opening=conf; dsearch=attempted=booked=rejected=cancelled=0
                        if prev is not None:
                            local,national,window=_flags(known,prev)
                            event_factor=1+.45*local+.19*national+.09*window
                            potential=gross*WEIGHTS[j-1]*event_factor
                            # Price elasticity is a synthetic structural assumption, not measured TBO behavior.
                            elasticity=(previous_price/(base*1.42))**(-.8)
                            dsearch=int(rng.poisson(max(.1,potential/.15)))
                            attempted=int(rng.binomial(dsearch,min(.65,max(.01,.15*elasticity))))
                            cancelled=int(rng.binomial(conf,min(.25,.018+(LEADS[j-1]-lead)/1700)))
                            booked=min(attempted,cap-conf+cancelled);rejected=attempted-booked
                            conf=conf-cancelled+booked
                            cs+=dsearch;cb+=booked;cc+=cancelled;cr+=rejected
                        remain=cap-conf
                        ever=int(bool(ever or remain==0 or rejected))
                        local,national,window=_flags(known,observed)
                        pressure=(1+.14*(seasonal-1)+.11*local+.035*national+.025*window+.12*(conf/cap)+.08*(1-lead/365))
                        quote=_quote(rng,base,pressure,remain,kind)
                        retail=max(100,round(base*1.38*pressure*rng.uniform(.91,1.09)))
                        ratio=f"{cs/cb:.6f}" if cb else ""
                        cw.writerow((product,s,a,lead,prev.isoformat() if prev else a,(observed-prev).days if prev else 0,split(service),
                            cap,opening,cancelled,dsearch,attempted,booked,rejected,conf,remain,int(remain==0),cs,cb,cc,cr,ratio,
                            previous_price,retail,*quote,local,national,window,PROVENANCE))
                        counts["checkpoints"]+=1; totals["sold_out_checkpoints"]+=int(remain==0)
                        previous_price=retail; last_price=retail;prev=observed
                    ow.writerow((product,s,(service+timedelta(days=1)).isoformat(),split(service),cap,cs,cb+cr,cb,cc,conf,cr,ever,last_price,PROVENANCE))
                    counts["outcomes"]+=1; counts[split(service)+"_outcomes"]+=1
                    totals.update(searches=cs,booking_requests=cb+cr,bookings=cb,cancellations=cc,capacity_rejections=cr,
                                  final_confirmed=conf,ever_sold_out=ever)
        manifest={"schema_version":VERSION,"provenance":PROVENANCE,"seed":seed,"start":start.isoformat(),"end":end.isoformat(),
                  "currency":"INR","money_unit":"integer_paise","leads":list(LEADS),"product_count":len(products),
                  "hotel_count":sum(p[1]=="hotel" for p in products),"flight_route_count":sum(p[1]=="flight" for p in products),
                  "source_market_hash":market_hash,"source_market_as_of":market_as_of,"hotel_catalog_hash":hotel_hash,
                  "counts":dict(counts),"totals":dict(totals),"sha256":{n:digest(tmp/n) for n in FILES},
                  "commercial_validated":False,"price_elasticity_synthetic":-.8,
                  "quote_capacity_rule":"mock suppliers share underlying pool; quantities cannot be summed",
                  "calendar_visibility":"synthetic notice assumption: national 365d, local 90d, uncertain 30d; source archive retrospective"}
        (tmp/"manifest.json").write_text(json.dumps(manifest,indent=2,sort_keys=True)+"\n",encoding="utf-8")
        tmp.rename(out)
        return manifest
    except BaseException:
        shutil.rmtree(tmp,ignore_errors=True);raise


def _check(condition,message):
    if not condition:raise ValueError(message)


def _row(reader,fields):
    _check(tuple(reader.fieldnames or ())==fields,"Unexpected columns")
    for row in reader:
        _check(None not in row and all(v is not None for v in row.values()),"Invalid CSV row")
        yield row


def verify(root:Path):
    m=json.loads((root/"manifest.json").read_text(encoding="utf-8"))
    _check(m["schema_version"]==VERSION and m["provenance"]==PROVENANCE and m["commercial_validated"] is False,"Wrong provenance/schema")
    _check(set(m["sha256"])==set(FILES),"Wrong file manifest")
    for n,h in m["sha256"].items():_check(digest(root/n)==h,f"Hash mismatch: {n}")
    with (root/"products.csv").open(encoding="utf-8",newline="") as f:
        products=list(_row(csv.DictReader(f),PRODUCT_FIELDS))
    ids=[p["product_id"] for p in products]
    _check(ids==sorted(set(ids)) and len(ids)==m["product_count"],"Invalid product catalog")
    _check({p["city"] for p in products}==set(CITIES) and all(p["provenance"]==PROVENANCE for p in products),"Market coverage/provenance")
    _check(sum(p["product_type"]=="hotel" for p in products)==m["hotel_count"]==45 and sum(p["product_type"]=="flight" for p in products)==m["flight_route_count"],"Product type counts")
    _check(m["leads"]==list(LEADS) and m["currency"]=="INR" and m["money_unit"]=="integer_paise","Units/lead schema")
    start,end=map(date.fromisoformat,(m["start"],m["end"]))
    _check(START<=start<=end<=END,"Invalid date range")
    counts=Counter();totals=Counter()
    with gzip.open(root/"checkpoints.csv.gz","rt",encoding="utf-8",newline="") as cf,gzip.open(root/"outcomes.csv.gz","rt",encoding="utf-8",newline="") as of:
        c=_row(csv.DictReader(cf),FIELDS);o=_row(csv.DictReader(of),OUTCOME_FIELDS)
        for day in dates(start,end):
            for pid in ids:
                conf=cs=cb=cc=cr=ever=last_price=0; prev=None;cap=None
                for lead in LEADS:
                    r=next(c,None);_check(r is not None,"Missing checkpoint")
                    a=day-timedelta(days=lead)
                    _check((r["product_id"],r["service_date"],r["as_of_date"],int(r["lead_days"]),r["split"],r["provenance"])==(pid,day.isoformat(),a.isoformat(),lead,split(day),PROVENANCE),"Checkpoint key/order")
                    nums={k:int(r[k]) for k in FIELDS[7:] if k not in ("look_to_book_ratio","provenance")}
                    _check(all(v>=0 for v in nums.values()),"Negative numeric value")
                    n=nums;capacity=n["capacity_units"];cap=capacity if cap is None else cap
                    _check(cap==capacity and cap>0 and n["opening_confirmed"]==conf,"Capacity or opening mismatch")
                    _check(r["interval_start_date"]==(prev or a).isoformat() and int(r["interval_days"])==(a-(prev or a)).days,"Interval timestamps")
                    _check(n["interval_retail_price_paise"]==last_price and n["retail_price_paise"]>0,"Price timeline")
                    _check(n["booking_requests_interval"]<=n["searches_interval"] and n["booking_requests_interval"]==n["booked_interval"]+n["rejected_interval"],"Funnel mismatch")
                    _check(n["cancelled_interval"]<=conf and n["booked_interval"]==min(n["booking_requests_interval"],cap-conf+n["cancelled_interval"]),"Stock-flow mismatch")
                    if prev is None:_check(not any(n[k] for k in ("searches_interval","booking_requests_interval","booked_interval","cancelled_interval")),"First checkpoint must be empty")
                    conf=conf-n["cancelled_interval"]+n["booked_interval"];remain=cap-conf
                    cs+=n["searches_interval"];cb+=n["booked_interval"];cc+=n["cancelled_interval"];cr+=n["rejected_interval"]
                    _check(remain>=0 and (conf,remain,int(remain==0))==(n["confirmed_units"],n["remaining_units"],n["sold_out"]),"Inventory reconciliation")
                    _check((cs,cb,cc,cr)==tuple(n[k] for k in ("cumulative_searches","cumulative_booked","cumulative_cancelled","cumulative_rejected")),"Cumulative counts")
                    _check(r["look_to_book_ratio"]==(f"{cs/cb:.6f}" if cb else ""),"Look-to-book reconciliation")
                    _check(all(n[k]>0 for k in ("quote_a_cost_paise","quote_b_cost_paise")) and all(0<=n[k]<=remain for k in ("quote_a_available_units","quote_b_available_units")),"Supplier quote invalid")
                    _check(all(n[k] in (0,1) for k in ("local_event_known","national_event_known","estimated_window_known")),"Event flags")
                    ever=int(bool(ever or n["sold_out"] or n["rejected_interval"]));prev=a;last_price=n["retail_price_paise"]
                    counts["checkpoints"]+=1;totals["sold_out_checkpoints"]+=n["sold_out"]
                r=next(o,None)
                expected=(pid,day.isoformat(),(day+timedelta(days=1)).isoformat(),split(day),cap,cs,cb+cr,cb,cc,conf,cr,ever,last_price,PROVENANCE)
                _check(r is not None and tuple(r[k] for k in OUTCOME_FIELDS)==tuple(map(str,expected)),"Final outcome mismatch")
                counts["outcomes"]+=1;counts[split(day)+"_outcomes"]+=1
                totals.update(searches=cs,booking_requests=cb+cr,bookings=cb,cancellations=cc,capacity_rejections=cr,final_confirmed=conf,ever_sold_out=ever)
        _check(next(c,None) is None and next(o,None) is None,"Unexpected extra rows")
    _check(dict(counts)==m["counts"] and dict(totals)==m["totals"],"Manifest counters mismatch")
    return {"status":"verified","schema_version":VERSION,"provenance":PROVENANCE,"products":len(ids),"counts":dict(counts),"totals":dict(totals)}


def export_events(dataset:Path,out:Path,start:date|None=None,end:date|None=None):
    """Deterministic, anonymous individual events linked to checkpoint aggregates.

    They are reconstructed synthetic events, not customer-level source data.
    Cancellations occur first, then searches; the booking subset fills capacity
    before capacity rejections. Events are ordered within each product/service date.
    """
    from datetime import datetime, time, timezone
    verification=verify(dataset)
    m=json.loads((dataset/"manifest.json").read_text(encoding="utf-8"))
    lo,hi=map(date.fromisoformat,(m["start"],m["end"]))
    start=start or lo;end=end or hi
    _check(lo<=start<=end<=hi,"Event range outside dataset")
    sidecar=out.with_name(out.name+".manifest.json")
    if out.exists() or sidecar.exists():raise FileExistsError(f"Refusing to replace existing event output: {out}")
    out.parent.mkdir(parents=True,exist_ok=True)
    work=Path(tempfile.mkdtemp(prefix=".events-",dir=out.parent))
    counts=Counter();expected=Counter()
    try:
        with gzip.open(dataset/"checkpoints.csv.gz","rt",encoding="utf-8",newline="") as f,zipped_writer(work/out.name,EVENT_FIELDS) as w:
            active={};group=None
            for r in _row(csv.DictReader(f),FIELDS):
                day=date.fromisoformat(r["service_date"])
                if not start<=day<=end:continue
                pid=r["product_id"];lead=int(r["lead_days"]);k=(pid,r["service_date"])
                if k!=group:active={};group=k
                n=int(r["searches_interval"]);booked=int(r["booked_interval"])
                blocked=int(r["rejected_interval"]);cancelled=int(r["cancelled_interval"])
                prefix=f"{pid}:{day.isoformat()}:{lead}"
                rng=random.Random(prefix+":"+str(m["seed"]))
                _check(len(active)==int(r["opening_confirmed"]),"Event opening inconsistency")
                a=datetime.combine(date.fromisoformat(r["interval_start_date"]),time.min,tzinfo=timezone.utc)
                b=datetime.combine(date.fromisoformat(r["as_of_date"]),time.min,tzinfo=timezone.utc)
                total=cancelled+n+booked;sequence=0
                def emit(kind,search="",booking="",outcome="",price=""):
                    nonlocal sequence
                    sequence+=1
                    ts=a+(b-a)*(sequence/(total+1))
                    w.writerow((f"{prefix}:{sequence}",kind,ts.isoformat(),pid,day.isoformat(),search,booking,outcome,price,1,PROVENANCE))
                    counts[kind]+=1
                for bid in rng.sample(sorted(active),cancelled):
                    sid,price=active.pop(bid);emit("cancellation",sid,bid,"",price)
                # Positions of booking-intent searches are shuffled; allocation
                # fills available capacity before recording refused requests.
                intent=set(rng.sample(range(n),booked+blocked)); remaining=booked
                for i in range(n):
                    sid=f"{prefix}:s{i}";price=r["interval_retail_price_paise"]
                    outcome="no_booking";bid=""
                    if i in intent:
                        if remaining:
                            bid=f"{prefix}:b{i}";outcome="confirmed";remaining-=1
                        else:outcome="capacity_rejected";counts["capacity_rejected_searches"]+=1
                    emit("search",sid,bid,outcome,price)
                    if bid:
                        active[bid]=(sid,price);emit("booking",sid,bid,"",price)
                expected.update(search=n,booking=booked,cancellation=cancelled,capacity_rejected_searches=blocked)
                _check(len(active)==int(r["confirmed_units"]) and remaining==0,"Event inventory reconciliation")
        _check(all(counts[k]==v for k,v in expected.items()),"Expanded event counts mismatch")
        result={"status":"generated_and_reconciled","provenance":PROVENANCE,"dataset_manifest_sha256":digest(dataset/"manifest.json"),
                "service_start":start.isoformat(),"service_end":end.isoformat(),"counts":dict(counts),
                "event_rows":sum(counts[k] for k in ("search","booking","cancellation")),
                "sha256":digest(work/out.name),"timestamp_timezone":"UTC",
                "ordering":"service-date/product/checkpoint/sequence; events within interval; cancel before new bookings",
                "note":"Reconstructed individual synthetic events, no personal/customer data; full export may be large."}
        (work/sidecar.name).write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
        (work/out.name).rename(out);(work/sidecar.name).rename(sidecar)
        return result
    finally:shutil.rmtree(work,ignore_errors=True)
