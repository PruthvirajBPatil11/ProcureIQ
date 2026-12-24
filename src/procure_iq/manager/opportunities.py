"""H3 deterministic opportunity screening and provisional event sensitivity.

Provider rank is not demand, attendance, or verified commercial availability.
No live provider data enters the trained H2 model or the settlement learner.
"""
from collections import Counter, defaultdict
from datetime import date, timedelta
from hashlib import sha256
import math
from .ledger import CITIES, canonical

VERSION = "h3-opportunity-v1"
TTL = timedelta(hours=24)
MAX_EVENTS = 500
MAX_UPLIFT_PCT = 10
CATEGORIES = frozenset({"conferences", "expos", "concerts", "festivals", "performing-arts", "sports"})
SOURCE = "https://docs.predicthq.com/api/events/search-events"


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


def snapshot(feed, now, today, end, city):
    """Freeze server-side, verified provider evidence; never accept client signals."""
    dropped = Counter()
    if feed is None or feed.status != "available":
        return {"status":"unavailable","events":[],"excluded":{}}
    if feed.total > len(feed.records) or feed.offset != 0:
        return {"status":"truncated","events":[],"excluded":{}}
    scopes = {s.city:s for s in feed.providers if s.provider == "predicthq"}
    # Geographic ambiguity for the same event across polling radii => review only.
    markets = defaultdict(set)
    for r in feed.records:
        if r.provider == "predicthq":
            markets[r.source_id].add(r.city)
    events = []
    for r in feed.records:
        if r.provider != "predicthq" or r.city not in CITIES or city not in ("all",r.city):
            continue
        if r.ends < today or r.starts >= end:
            continue
        s = scopes.get(r.city)
        if (r.stale or r.batch_status != "ok" or not s or s.stale or
            s.snapshot_status != "ok" or s.last_attempt_status != "ok" or
            s.snapshot_at != r.retrieved_at or s.last_attempt_at != r.retrieved_at or
            not timedelta(0) <= now-r.retrieved_at <= TTL or
            r.first_seen_at > r.retrieved_at or
            (r.provider_updated_at is not None and r.provider_updated_at > now)):
            dropped["stale_partial_or_unverified"] += 1; continue
        if (r.priority != "event_review" or r.provider_rank is None or
            r.provider_rank < 60 or r.category not in CATEGORIES or
            r.source_reference != SOURCE):
            dropped["review_only_or_low_relevance"] += 1; continue
        if len(markets[r.source_id]) != 1:
            dropped["ambiguous_market"] += 1; continue
        # No event outside an actual date window, or farther than the worker's
        # 45-day search horizon; long-running events remain date-scoped.
        if r.starts > today+timedelta(days=44):
            dropped["outside_live_window"] += 1; continue
        events.append({"source_id":r.source_id,"city":r.city,"title":r.title,
             "category":r.category,"starts":r.starts.isoformat(),"ends":r.ends.isoformat(),
             "rank":r.provider_rank,"retrieved_at":r.retrieved_at.isoformat(),
             "first_seen_at":r.first_seen_at.isoformat(),
             "updated_at":r.provider_updated_at.isoformat() if r.provider_updated_at else None,
             "source_url":SOURCE})
    # Non-additive matching: one scoped event can contribute at most once.
    # Deduplicate identical payloads deterministically; conflicts are review-only.
    byid=defaultdict(list)
    for e in events:byid[(e["city"],e["source_id"])].append(e)
    unique=[]
    for rows in byid.values():
        if any(r!=rows[0] for r in rows):dropped["conflicting_duplicate"]+=len(rows)
        else:unique.append(rows[0])
    unique.sort(key=lambda e:(e["city"],e["starts"],-e["rank"],e["source_id"]))
    if len(unique)>MAX_EVENTS:
        return {"status":"oversize","events":[],"excluded":dict(dropped)}
    return {"status":"eligible" if unique else "no_eligible_events","events":unique,"excluded":dict(dropped)}


def event_dates(events, city, start, end, today):
    """At most one additional strong event date in each market/month window."""
    dates=[]
    for e in events:
        if e["city"]!=city:continue
        candidate=max(start,date.fromisoformat(e["starts"]))
        if candidate<end and candidate<=date.fromisoformat(e["ends"]) and candidate<=today+timedelta(days=44):
            dates.append((-e["rank"],candidate,e["source_id"]))
    return [min(dates)[1]] if dates else []


def adjust(c,events,today):
    base=c["demand"][:]
    f=c.get("history_forecast")
    service=date.fromisoformat(c["service_date"])
    matches=[e for e in events if e["city"]==c["city"] and e["starts"]<=c["service_date"]<=e["ends"]
             and today<service<=today+timedelta(days=44)]
    selected=min(matches,key=lambda e:(-e["rank"],e["source_id"])) if matches else None
    # H2 calendar flags already encode provisional event effects. Do not stack.
    pct=(10 if selected["rank"]>=80 else 5) if selected and f and not any(f["calendar_flags"]) else 0
    demand=[d if i<2 else d*(100+pct)//100 for i,d in enumerate(base)]
    return c|{"demand":demand,"event_sensitivity":{"version":VERSION,"uplift_pct":pct,
        "no_event_demand":base,"matched_event":selected,
        "reason":("bounded_assumption" if pct else "calendar_overlap" if selected and f and any(f["calendar_flags"])
                  else "no_eligible_date_match"),
        "calibrated":False,"price_changed":False,"adverse_scenarios_preserved":True}}


def no_event_position(c):
    demand=c.get("event_sensitivity",{}).get("no_event_demand",c["demand"])
    profits=[min(c["units"],d)*v-c["capital_paise"] for d,v in zip(demand,c["net_prices"],strict=True)]
    return c|{"demand":demand,"scenario_profits_paise":profits}


def score(o,penalty):
    """Comparable per-capital score; ranking is not the portfolio objective."""
    capital=o["capital_paise"]
    profits=o["scenario_profits_paise"]
    contribution=sum(profits)//len(profits)
    tail=(sum(sorted((max(0,-p) for p in profits),reverse=True)[:2])+1)//2
    expected_bp=contribution*10000//capital
    downside_bp=math.ceil(tail*10000/capital)
    h=o.get("history_forecast")
    scarcity=availability_penalty=0
    prob=blocked=available=None
    if h:
        prob=h["future_sold_out_probability"]
        hist=h["history_profile"]
        booked=hist["booked_cumulative"]; rejected=hist["rejected_cumulative"]
        blocked=rejected/(booked+rejected) if booked+rejected else 0
        available=hist["available_units"]
        # At most 5 percentage points combined scarcity bonus, never a purchase gate.
        scarcity=round(350*prob+150*blocked)
        # Historical headroom, not a confirmed quote or quantity: soft penalty only.
        availability_penalty=round(500*(1-min(1,available/o["units"])))
    value=expected_bp-math.ceil(penalty*downside_bp)+scarcity-availability_penalty
    return {"score_bp":value,"expected_return_bp":expected_bp,"tail_loss_bp":downside_bp,
        "scarcity_bonus_bp":scarcity,"archive_availability_penalty_bp":availability_penalty,
        "future_stockout_probability":prob,"historical_blocked_request_share":blocked,
        "archived_available_units":available,"quote_status":"mock_quote_not_real" if o.get("supplier_quote") else "modeled_not_confirmed",
        "expected_contribution_paise":contribution,"tail_loss_paise":tail}


def rank_options(options,penalty):
    """One best ranked lot per product/date; retain every option for optimization."""
    enriched=[o|{"opportunity":score(o,penalty)} for o in options]
    ordered=sorted(enriched,key=lambda o:(-o["opportunity"]["score_bp"],-o["opportunity"]["expected_contribution_paise"],o["key"],o["units"]))
    best={}
    for o in ordered:
        best.setdefault(o["key"],o)
    ranks={key:i for i,key in enumerate(best,1)}
    for o in enriched:o["opportunity"]["rank"]=ranks[o["key"]]
    return enriched,list(best.values())


def shortlist(best,positions,limit=12):
    chosen={(o["key"],o["units"]) for o in positions}
    return [{"rank":o["opportunity"]["rank"],"key":o["key"],"product":o["product"],"city":o["city"],
        "service_date":o["service_date"],"units":o["units"],"capital_paise":o["capital_paise"],
        "selected":(o["key"],o["units"]) in chosen,"opportunity":o["opportunity"],
        "event_uplift_pct":o.get("event_sensitivity",{}).get("uplift_pct",0),
        "event":(o.get("event_sensitivity",{}).get("matched_event") or {}).get("title"),
        "event_evidence":o.get("event_sensitivity",{}).get("matched_event"),
        "no_event_expected_contribution_paise":sum(no_event_position(o)["scenario_profits_paise"])//20,
        **({"supplier_quote":o["supplier_quote"],"purchase_strategy":o["purchase_strategy"]} if o.get("supplier_quote") else {})}
        for o in best[:limit]]
