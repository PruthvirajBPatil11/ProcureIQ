"""Documented PredictHQ and Open-Meteo adapters; input contract validation."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from procure_iq.agents.live_feed.contracts import IST, Signal
from procure_iq.agents.live_feed.http import ProviderError, get_json

EVENT_CATEGORIES=("conferences","expos","concerts","festivals","performing-arts","community",
                  "sports","public-holidays","observances","academic")
EVENT_REF="https://docs.predicthq.com/api/events/search-events"
WEATHER_REF="https://open-meteo.com/en/docs"


@dataclass
class FetchResult:
    records: list[Signal]
    partial: bool = False
    rejected: int = 0


def parse_time(value):
    t=datetime.fromisoformat(value)
    if t.utcoffset() is None:
        raise ValueError("missing provider time zone")
    return t.astimezone(timezone.utc)


def parse_event(row, city, start, end, settings):
    if row["country"]!="IN" or row["category"] not in EVENT_CATEGORIES:
        raise ValueError("outside configured country/category")
    if row["state"]!="active":
        raise ValueError("nonactive event")
    a,b=parse_time(row["start"]).astimezone(IST),parse_time(row["end"]).astimezone(IST)
    if b<a or b.date()<start or a.date()>end:
        raise ValueError("event outside requested interval")
    rank=row.get("local_rank")
    high=rank is not None and int(rank)>=settings.local_rank_review
    return Signal(provider="predicthq",source_id=row["id"],city=city,title=row["title"],
                  category=row["category"],starts=a.date(),ends=b.date(),
                  priority="event_review" if high else "monitor",
                  reason="Provider local relevance rank meets review threshold." if high
                         else "Provider event in market search; review availability independently.",
                  provider_rank=rank,estimated_attendance=row.get("phq_attendance"),
                  provider_updated_at=parse_time(row["updated"]) if row.get("updated") else None,
                  source_reference=EVENT_REF)


def fetch_events(city, settings, now, token, *, request=get_json):
    center=settings.cities[city]
    start=now.astimezone(IST).date()
    end=start+timedelta(days=settings.event_days-1)
    params={"country":"IN","within":f"{settings.radius_km}km@{center.latitude},{center.longitude}",
            "active.gte":str(start),"active.lte":str(end),"active.tz":"Asia/Kolkata",
            "category":",".join(EVENT_CATEGORIES),"state":"active","sort":"start",
            "limit":settings.event_page_size}
    records={}
    rejected=0
    partial=False
    for page in range(settings.event_max_pages):
        data=request("predicthq",params|{"offset":page*settings.event_page_size},
                     {"Authorization":"Bearer "+token},settings)
        results=data.get("results")
        if (not isinstance(results,list) or len(results)>settings.event_page_size
                or "next" not in data or (data["next"] is not None and not isinstance(data["next"],str))
                or not isinstance(data.get("count"),int) or data["count"]<0
                or not isinstance(data.get("overflow",False),bool)):
            raise ProviderError("invalid PredictHQ page shape")
        for row in results:
            try:
                item=parse_event(row,city,start,end,settings)
            except (ValueError,KeyError,TypeError,OverflowError):
                rejected+=1
                continue
            if item.source_id in records and item!=records[item.source_id]:
                rejected+=1  # changing duplicate: first seen within this poll retained
            else:
                records[item.source_id]=item
        more=bool(data["next"])
        partial=partial or bool(data.get("overflow",False))
        if not more:
            break
        # Rebuild from fixed endpoint, never trust the next URL.
        if not results:
            partial=True
            break
        if page+1==settings.event_max_pages:
            partial=True
    return FetchResult(list(records.values()),partial or rejected>0,rejected)


def fetch_weather(city, settings, now, mode, key=None, *, request=get_json):
    center=settings.cities[city]
    params={"latitude":center.latitude,"longitude":center.longitude,
            "timezone":"Asia/Kolkata","forecast_days":settings.weather_days,
            "daily":"weather_code,precipitation_sum,wind_gusts_10m_max",
            "precipitation_unit":"mm","wind_speed_unit":"kmh"}
    if mode=="commercial":
        params["apikey"]=key
    data=request("weather_"+mode,params,{},settings)
    daily,units=data.get("daily"),data.get("daily_units")
    names=("time","weather_code","precipitation_sum","wind_gusts_10m_max")
    if (not isinstance(daily,dict) or not isinstance(units,dict)
            or units.get("precipitation_sum")!="mm" or units.get("wind_gusts_10m_max")!="km/h"
            or any(not isinstance(daily.get(n),list) for n in names)):
        raise ProviderError("invalid Open-Meteo daily schema or units")
    length=len(daily["time"])
    if length==0 or length>settings.weather_days or any(len(daily[n])!=length for n in names):
        raise ProviderError("invalid Open-Meteo daily array lengths")
    if data.get("utc_offset_seconds")!=19800:
        raise ProviderError("unexpected Open-Meteo timezone offset")
    today=now.astimezone(IST).date()
    records=[]
    rejected=0
    seen=set()
    for d,code,rain,gust in zip(*(daily[n] for n in names),strict=True):
        try:
            day=date.fromisoformat(d)
            if day in seen or not today<=day<today+timedelta(days=settings.weather_days):
                raise ValueError("duplicate or out-of-range day")
            seen.add(day)
            heavy=float(rain)>=settings.rain_review_mm or float(gust)>=settings.gust_review_kmh or int(code) in (95,96,99)
            records.append(Signal(provider="weather",source_id=f"{city}:{day}",city=city,
                title="Daily weather forecast",category="weather",starts=day,ends=day,
                priority="weather_review" if heavy else "monitor",
                reason="Weather forecast meets illustrative review rule; not an official warning." if heavy
                       else "Weather forecast below illustrative review thresholds.",
                weather_code=code,precipitation_mm=rain,gust_kmh=gust,source_reference=WEATHER_REF))
        except (ValueError,TypeError,OverflowError):
            rejected+=1
    return FetchResult(records,length!=settings.weather_days or rejected>0,rejected)
