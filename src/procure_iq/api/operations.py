"""Bounded local HTTP policy, request IDs, redacted audit and operational metrics."""

from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
import json
import ipaddress
import logging
import os
import re
import sys
from threading import Lock
import time
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse

MAX_BODY = 4096
PLAN_LIMIT = 0  # Local planner: unlimited plan requests by default.
FAILURE_LIMIT = 20
WINDOW = 60
LOG = logging.getLogger("procure_iq.audit")


def configure_audit():
    if not LOG.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)
    LOG.propagate = False


def route_label(path):
    if path in ("/","/health","/ready","/metrics","/api/v2/operations","/api/v2/validation"):
        return path
    if path in ("/manager", "/api/v2/summary", "/api/v2/inventory", "/api/v2/audit",
                "/api/v2/hotel-catalog", "/api/v2/signals", "/api/v2/calendar", "/api/v2/market-context", "/api/v2/live-context", "/api/v2/buying/plans", "/api/v2/budget", "/api/v2/verify", "/api/v2/performance"):
        return path
    if re.fullmatch(r"/api/v2/buying/plans/[^/]+(/approve|/explain)?", path):
        return "/api/v2/buying/plans/{plan_id}"+("/"+path.rsplit("/",1)[1] if path.endswith(("/approve","/explain")) else "")
    if re.fullmatch(r"/api/v2/inventory/[^/]+/(price|settlements|expire)", path):
        return "/api/v2/inventory/{lot_id}/"+path.rsplit("/",1)[1]
    if path.startswith("/assets/"):
        return "/assets/{file}"
    return "other"


class Limiter:
    """Fixed-size process-local sliding window; no attacker-controlled key map."""
    def __init__(self, limit, window=WINDOW, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self.timestamps = deque(maxlen=limit)
        self.lock = Lock()

    def allow(self):
        with self.lock:
            now = self.clock()
            while self.timestamps and now-self.timestamps[0] >= self.window:
                self.timestamps.popleft()
            if len(self.timestamps) >= self.limit:
                return False
            self.timestamps.append(now)
            return True


class Telemetry:
    def __init__(self):
        self.lock = Lock()
        self.counts = Counter()
        self.latencies = defaultdict(float)
        self.duration_counts = Counter()

    def record(self, route, status, elapsed):
        with self.lock:
            self.counts[(route,str(status//100)+"xx")] += 1
            self.latencies[route] += elapsed
            self.duration_counts[route] += 1

    def render(self):
        with self.lock:
            lines = ["# HELP procureiq_http_requests_total Completed HTTP requests by route and status class.",
                     "# TYPE procureiq_http_requests_total counter"]
            for (route,status),count in sorted(self.counts.items()):
                lines.append(f'procureiq_http_requests_total{{route="{route}",status_class="{status}"}} {count}')
            lines += ["# HELP procureiq_http_request_duration_seconds Request durations (sum and count).",
                      "# TYPE procureiq_http_request_duration_seconds summary"]
            for route,count in sorted(self.duration_counts.items()):
                lines.append(f'procureiq_http_request_duration_seconds_count{{route="{route}"}} {count}')
                lines.append(f'procureiq_http_request_duration_seconds_sum{{route="{route}"}} {self.latencies[route]:.6f}')
            return "\n".join(lines)+"\n"


class OperationsMiddleware:
    def __init__(self, app, access, telemetry, test_mode=False):
        self.app, self.access, self.telemetry = app, access, telemetry
        self.test_mode = test_mode
        # A zero limit disables only purchase-plan throttling. Authentication,
        # request size, role checks and concurrency controls are unchanged.
        configured_limit = int(os.environ.get("PROCURE_IQ_PLAN_LIMIT", str(PLAN_LIMIT)))
        if not 0 <= configured_limit <= 1000:
            raise ValueError("PROCURE_IQ_PLAN_LIMIT must be between 0 and 1000")
        self.plans = Limiter(configured_limit) if configured_limit else None
        self.failures = Limiter(FAILURE_LIMIT)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope,receive,send)
        started = time.perf_counter()
        request_id = uuid4().hex
        path = scope["path"]
        route = route_label(path)
        method = scope["method"]
        headers = Headers(scope=scope)
        status = 500
        response_started = False
        role = "anonymous"

        async def output(message):
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status = message["status"]
                response_started = True
                h = MutableHeaders(scope=message)
                h["X-Request-ID"] = request_id
                h["X-Content-Type-Options"] = "nosniff"
                h["Referrer-Policy"] = "no-referrer"
                h["X-Frame-Options"] = "DENY"
                h["Cache-Control"] = "no-store"
                if path not in ("/docs","/redoc","/docs/oauth2-redirect"):
                    h["Content-Security-Policy"] = ("default-src 'self'; script-src 'self'; style-src 'self'; "
                        "img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
            await send(message)

        async def reject(code,message,extra=None):
            await JSONResponse({"detail":message},status_code=code,headers=extra)(scope,receive,output)

        try:
            if self.access.mode=="local":
                client = (scope.get("client") or ("",0))[0]
                try:
                    loopback = ipaddress.ip_address(client).is_loopback
                except ValueError:
                    loopback = self.test_mode and client=="testclient"
                if not loopback:
                    return await reject(403,"Unauthenticated local mode is limited to loopback clients.")
            public = path in ("/health","/ready") and method in ("GET","HEAD")
            if public:
                role = "probe"
            else:
                role = self.access.authenticate(headers.get("authorization")) or "anonymous"
                if role == "anonymous":
                    if not self.failures.allow():
                        return await reject(429,"Too many authentication failures.",{"Retry-After":str(WINDOW)})
                    return await reject(401,"Authentication required.",
                                        {"WWW-Authenticate":'Basic realm="ProcureIQ", charset="UTF-8"'})
                if role == "viewer" and (method not in ("GET","HEAD") or path=="/metrics"):
                    return await reject(403,"Planner role required.")
            scope.setdefault("state",{})["role"] = role
            if method == "POST":
                origin = headers.get("origin")
                url = Request(scope).url
                if (origin and origin != f"{url.scheme}://{url.netloc}") or headers.get("sec-fetch-site")=="cross-site":
                    return await reject(403,"Cross-origin simulation requests are refused.")
                if headers.get("content-type","").split(";",1)[0].strip().lower() != "application/json":
                    return await reject(415,"Use application/json.")
                lengths = headers.getlist("content-length")
                if len(lengths)!=1 or not lengths[0].isascii() or not lengths[0].isdigit() or len(lengths[0])>8 or int(lengths[0])>MAX_BODY:
                    return await reject(413,"A bounded JSON body is required.")
                declared = int(lengths[0])
                body = bytearray()
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    if message["type"] != "http.request":
                        return await reject(400,"Invalid request stream.")
                    chunk = message.get("body",b"")
                    if len(body)+len(chunk)>MAX_BODY:
                        return await reject(413,"JSON body exceeds limit.")
                    body.extend(chunk)
                    if not message.get("more_body",False):
                        break
                if len(body)!=declared:
                    return await reject(400,"Content-Length mismatch.")
                if self.access.mode=="required" and path == "/api/v2/buying/plans" and self.plans is not None and not self.plans.allow():
                    return await reject(429,"Plan request limit reached.",{"Retry-After":str(WINDOW)})
                replayed = False
                async def replay():
                    nonlocal replayed
                    if not replayed:
                        replayed = True
                        return {"type":"http.request","body":bytes(body),"more_body":False}
                    return await receive()
                return await self.app(scope,replay,output)
            return await self.app(scope,receive,output)
        except Exception:
            # No exception text, query, payload, credentials or arbitrary path in audit.
            if not response_started:
                return await reject(500,"Internal service error.")
            raise
        finally:
            elapsed = time.perf_counter()-started
            self.telemetry.record(route,status,elapsed)
            LOG.info(json.dumps({"timestamp":datetime.now(timezone.utc).isoformat(),
                "event":"http_request","request_id":request_id,"method":method if method in
                ("GET","HEAD","POST","OPTIONS","PUT","DELETE","PATCH") else "other","route":route,
                "status":status,"role":role,"duration_ms":round(elapsed*1000,3)},separators=(",",":")))
