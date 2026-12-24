"""Bounded event-only polling. Tokens and failures never enter recommendations."""
from datetime import datetime, timezone
from procure_iq.agents.live_feed.credentials import provider_credentials
from procure_iq.agents.live_feed.http import ProviderError, get_json
from procure_iq.agents.live_feed.providers import fetch_events
from procure_iq.agents.live_feed.store import append_batch


def poll(path,settings,cities,*,environ=None,clock=None,request=get_json):
    clock=clock or (lambda: datetime.now(timezone.utc))
    environ=provider_credentials() if environ is None else environ
    if not cities or len(set(cities))!=len(cities) or any(c not in settings.cities for c in cities):
        raise ValueError("select unique configured cities")
    token=environ.get("PREDICTHQ_TOKEN","").strip()
    results=[];deferred=False
    for city in cities:
        error=("provider deferred after auth or rate-limit failure" if deferred else
               "PREDICTHQ_TOKEN not configured" if not token else
               "PREDICTHQ_TOKEN has invalid format" if len(token)>4096 or any(not 33<=ord(c)<=126 for c in token) else None)
        if error:
            results.append(append_batch(path,"predicthq",city,clock(),"skipped",error=error))
            continue
        try:
            fetched=fetch_events(city,settings,clock(),token,request=request)
            if fetched.rejected and not fetched.records:
                results.append(append_batch(path,"predicthq",city,clock(),"failed",
                                             error="all provider records rejected",rejected=fetched.rejected))
            else:
                results.append(append_batch(path,"predicthq",city,clock(),"partial" if fetched.partial else "ok",
                    fetched.records,rejected=fetched.rejected,error="incomplete or rejected provider records" if fetched.partial else None))
        except ProviderError as exc:
            if str(exc).startswith(("provider HTTP 401","provider HTTP 403","provider HTTP 429")):deferred=True
            results.append(append_batch(path,"predicthq",city,clock(),"failed",error=str(exc)))
    return results
