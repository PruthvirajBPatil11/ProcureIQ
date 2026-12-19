"""Fixed HTTPS endpoints, bounded retries, no redirects or secret-bearing errors."""
from http.client import HTTPException
import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

ENDPOINTS = {
    "predicthq": "https://api.predicthq.com/v1/events/",
    "weather_demo": "https://api.open-meteo.com/v1/forecast",
    "weather_commercial": "https://customer-api.open-meteo.com/v1/forecast",
}
MAX_BYTES = 2_000_000


class ProviderError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def reject_nonfinite(_value):
    raise ValueError("nonfinite JSON")


def get_json(endpoint, params, headers, settings, *, opener=None, sleep=time.sleep):
    # endpoint is a fixed internal key; never follow provider-supplied pagination URLs.
    if endpoint not in ENDPOINTS:
        raise ProviderError("unsupported provider endpoint")
    opener = opener or build_opener(NoRedirect())
    request = Request(ENDPOINTS[endpoint]+"?"+urlencode(params),
                      headers={"Accept":"application/json","User-Agent":"ProcureIQ/0.11.1",**headers})
    for attempt in range(settings.attempts):
        delay=2**attempt
        try:
            with opener.open(request, timeout=settings.timeout_seconds) as response:
                raw=response.read(MAX_BYTES+1)
                if len(raw)>MAX_BYTES:
                    raise ProviderError("provider response exceeded size limit")
                try:
                    value=json.loads(raw,parse_constant=reject_nonfinite)
                except (UnicodeError, ValueError):
                    raise ProviderError("provider response was not valid JSON") from None
                if not isinstance(value,dict):
                    raise ProviderError("provider response was not an object")
                return value
        except HTTPError as exc:
            code=exc.code
            retry_after=exc.headers.get("Retry-After","") if exc.headers else ""
            exc.close()
            if code not in (429,500,502,503,504):
                raise ProviderError(f"provider HTTP {code}") from None
            if retry_after.isdigit():
                # Do not retry earlier than a long provider-imposed delay.
                if int(retry_after)>30:
                    raise ProviderError(f"provider HTTP {code}; retry later") from None
                delay=max(delay,int(retry_after))
            elif retry_after:
                # HTTP-date or unknown value: defer to next scheduled poll.
                raise ProviderError(f"provider HTTP {code}; retry later") from None
            error=f"provider HTTP {code}"
        except (URLError, TimeoutError, OSError, HTTPException):
            error="provider connection or timeout failure"
        if attempt+1==settings.attempts:
            raise ProviderError(error)
        sleep(delay)
    raise ProviderError("provider request failed")
