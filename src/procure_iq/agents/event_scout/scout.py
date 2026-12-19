"""Point-in-time event matching. No web fetch, LLM, labels or forecast adjustment."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import json

from procure_iq.agents.event_scout.contracts import EventSignal, Match, Notice, ScoutSettings, Snapshot
from procure_iq.data.contracts import MarketEvent
from procure_iq.simulate.market import read_rows


def parse_notices(value, cities):
    if not isinstance(value, list) or len(value) > 100:
        raise ValueError("notices must be a JSON array of at most 100 records")
    notices = [Notice.model_validate(row) for row in value]
    ids = [n.notice_id for n in notices]
    # Deduplicate exact event references as well as operator IDs. Different sources
    # are separate assertions, not independent confidence or multiplicative effects.
    keys = [(str(n.source_url), n.city, n.starts, n.ends, n.kind) for n in notices]
    if len(ids) != len(set(ids)) or len(keys) != len(set(keys)):
        raise ValueError("duplicate notice ID or source/city/date/kind")
    if any(n.city not in cities for n in notices):
        raise ValueError("notice city is absent from the inventory catalogue")
    return sorted(notices, key=lambda n: n.notice_id)


def load_notices(path: Path | None, cities):
    if path is None:
        return []
    if path.stat().st_size > 512_000:
        raise ValueError("notice import exceeds 512 KB")
    return parse_notices(json.loads(path.read_text(encoding="utf-8")), cities)


def read_events(world, manifest):
    events = [MarketEvent.model_validate(row) for row in read_rows(world/"events.csv.gz")]
    cities = {row["city"] for row in read_rows(world/"catalog.csv.gz")}
    if len(events) != manifest["events"] or len({e.event_id for e in events}) != len(events):
        raise ValueError("event catalogue count or duplicate mismatch")
    if any(e.city not in cities or e.known_at.utcoffset() != timedelta(0) for e in events):
        raise ValueError("event catalogue city or UTC mismatch")
    return sorted(events, key=lambda e: e.event_id), cities


def priority(event: MarketEvent, settings: ScoutSettings):
    demand = Decimal(str(event.demand_multiplier))
    price = Decimal(str(event.price_multiplier))
    if demand <= settings.disruption_demand_ratio or price <= settings.disruption_price_ratio:
        return "disruption_review", "Scenario downward multiplier meets disruption review threshold."
    if demand >= settings.surge_demand_ratio or price >= settings.surge_price_ratio:
        return "surge_review", "Scenario upward multiplier meets surge review threshold."
    return "monitor", "Scenario multipliers do not meet either review threshold."


def groups_from_ranking(ranking):
    groups = defaultdict(list)
    seen = set()
    for row in read_rows(ranking/"opportunities.csv.gz"):
        at = datetime.fromisoformat(row["observed_at"])
        if at.utcoffset() != timedelta(0) or at.time() != time():
            raise ValueError("event scout requires UTC midnight ranking cutoffs")
        service = date.fromisoformat(row["service_date"])
        if (service-at.date()).days != int(row["lead_days"]) or service <= at.date():
            raise ValueError("invalid ranking lead")
        if row["row_id"] in seen or row["qualified"] not in ("True", "False"):
            raise ValueError("duplicate or invalid ranking row")
        seen.add(row["row_id"])
        groups[at.date()].append(row)
    return dict(groups)


def build_snapshot(day, rows, events, notices, settings, currency):
    cutoff = datetime.combine(day, time(), timezone.utc)
    horizon = day + timedelta(days=settings.lookahead_days)
    visible = [e for e in events if e.known_at <= cutoff]
    # Independently reconcile the known_event_count from Phase 5 for EVERY row,
    # including screened-out rows and service dates outside the scout horizon.
    for row in rows:
        service = date.fromisoformat(row["service_date"])
        expected = sum(e.city == row["city"] and e.starts <= service <= e.ends for e in visible)
        if int(row["known_event_count"]) != expected:
            raise ValueError("ranking event visibility mismatch")
    affected, qualified = set(), set()
    signals = []

    def signal(meta):
        if meta["ends"] < day or meta["starts"] > horizon:
            return
        matches = [r for r in rows if r["city"] == meta["city"]
                   and max(day, meta["starts"]) <= date.fromisoformat(r["service_date"])
                   <= min(horizon, meta["ends"])]
        matches.sort(key=lambda r: (r["rank"] == "", int(r["rank"] or 0), r["row_id"]))
        accepted = [r for r in matches if r["qualified"] == "True"]
        affected.update(r["row_id"] for r in matches)
        qualified.update(r["row_id"] for r in accepted)
        preview = [Match(row_id=r["row_id"], product_id=r["product_id"], product_type=r["product_type"],
                         service_date=r["service_date"], rank=int(r["rank"]) if r["rank"] else None,
                         qualified=r["qualified"] == "True", demand_p50=r["demand_p50"],
                         price_p50=r["price_p50"], market_quote=r["market_quote"])
                   for r in matches[:settings.preview_rows]]
        signals.append(EventSignal(**meta, affected_rows=len(matches),
                                   qualified_rows=len(accepted),
                                   hotel_rows=sum(r["product_type"] == "hotel" for r in matches),
                                   flight_rows=sum(r["product_type"] == "flight" for r in matches),
                                   preview=preview))

    for e in visible:
        review, reason = priority(e, settings)
        signal(dict(event_id="synthetic:"+e.event_id, title=e.kind.replace("_", " ").title(),
                    city=e.city, kind=e.kind, starts=e.starts, ends=e.ends, known_at=e.known_at,
                    published_at=None, source_url=None, provenance="synthetic",
                    demand_multiplier=str(e.demand_multiplier), price_multiplier=str(e.price_multiplier),
                    priority=review, reason=reason))
    for n in notices:
        if n.first_seen_at <= cutoff:
            signal(dict(event_id="notice:"+n.notice_id, title=n.title, city=n.city,
                        kind=n.kind, starts=n.starts, ends=n.ends, known_at=n.first_seen_at,
                        published_at=n.published_at, source_url=str(n.source_url),
                        provenance="operator_asserted_unverified", demand_multiplier=None,
                        price_multiplier=None, priority="unverified_notice",
                        reason="Operator assertion; review source and timestamp. No forecast adjustment."))
    ordering = {"disruption_review":0, "unverified_notice":1, "surge_review":2, "monitor":3}
    signals.sort(key=lambda s: (ordering[s.priority],s.starts,s.city,s.event_id))
    return Snapshot(as_of=day, lookahead_days=settings.lookahead_days, currency=currency,
                    events=signals, unique_affected_rows=len(affected),
                    unique_qualified_rows=len(qualified), candidate_count=len(rows))
