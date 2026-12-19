"""Operator-run polling. All network and credential use remains out of the API process."""
from datetime import datetime, timezone

from procure_iq.agents.live_feed.credentials import provider_credentials
from procure_iq.agents.live_feed.http import ProviderError, get_json
from procure_iq.agents.live_feed.providers import fetch_events, fetch_weather
from procure_iq.agents.live_feed.store import append_batch, PROVIDERS


def poll(path,settings,cities,providers,weather_mode,*,environ=None,clock=None,request=get_json):
    clock=clock or (lambda: datetime.now(timezone.utc))
    environ=provider_credentials() if environ is None else environ
    if (not cities or len(set(cities))!=len(cities) or any(c not in settings.cities for c in cities)
            or not providers or len(set(providers))!=len(providers) or any(p not in PROVIDERS for p in providers)):
        raise ValueError("select unique configured cities and providers")
    results=[]
    deferred=set()
    for city in cities:
        for provider in providers:
            token=environ.get("PREDICTHQ_TOKEN","").strip()
            key=environ.get("OPEN_METEO_API_KEY","").strip()
            mode=weather_mode if provider=="weather" else None
            error=None
            if provider in deferred:
                error="provider deferred after auth or rate-limit failure in this poll"
            elif provider=="predicthq" and not token:
                error="PREDICTHQ_TOKEN not configured"
            elif provider=="predicthq" and (len(token)>4096 or any(not 33<=ord(c)<=126 for c in token)):
                error="PREDICTHQ_TOKEN has invalid format"
            elif provider=="weather" and mode not in ("demo","commercial"):
                error="select demo (non-commercial) or commercial weather mode"
            elif provider=="weather" and mode=="commercial" and not key:
                error="OPEN_METEO_API_KEY not configured"
            elif provider=="weather" and mode=="commercial" and (len(key)>4096 or any(not 33<=ord(c)<=126 for c in key)):
                error="OPEN_METEO_API_KEY has invalid format"
            if error:
                results.append(append_batch(path,provider,city,clock(),"skipped",error=error,weather_mode=mode))
                continue
            start=clock()
            try:
                fetched=(fetch_events(city,settings,start,token,request=request) if provider=="predicthq"
                         else fetch_weather(city,settings,start,mode,key,request=request))
                if fetched.rejected and not fetched.records:
                    results.append(append_batch(path,provider,city,clock(),"failed",
                                  error="all provider records rejected",rejected=fetched.rejected,weather_mode=mode))
                    continue
                results.append(append_batch(path,provider,city,clock(),"partial" if fetched.partial else "ok",
                               fetched.records,rejected=fetched.rejected,weather_mode=mode,
                               error="incomplete or rejected provider records" if fetched.partial else None))
            except ProviderError as exc:
                if str(exc).startswith(("provider HTTP 401","provider HTTP 403","provider HTTP 429")):
                    deferred.add(provider)
                # ProviderError strings are intentionally sanitized at the provider boundary.
                results.append(append_batch(path,provider,city,clock(),"failed",error=str(exc),weather_mode=mode))
    return results
