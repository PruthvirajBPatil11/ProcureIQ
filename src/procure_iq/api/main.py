"""Standalone manager-only application. No historical artifact service."""
import os
from pathlib import Path
import sqlite3

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from procure_iq import __version__
from procure_iq.api.access import Access, init_access
from procure_iq.api.operations import OperationsMiddleware, Telemetry, configure_audit
from procure_iq.manager.ledger import Ledger, LedgerError
from procure_iq.manager.calendar import CalendarReview
from procure_iq.manager.buying import BuyingEngine, load_policy
from procure_iq.manager.market import load_market
from procure_iq.manager.validation import reference
from procure_iq.manager.routes import router
from procure_iq.agents.live_feed.contracts import load_settings
from procure_iq.agents.live_feed.store import latest as latest_live_feed, DB_RELATIVE


def state_directory(root):
    return Path(os.environ.get("PROCURE_IQ_STATE_DIR", str(root/"data"/"manager"))).resolve()


def create_app(root: Path | None = None, *, test_mode=False, auth_mode=None, access_path=None):
    explicit_root = root is not None
    root = Path(root or os.getenv("PROCURE_IQ_ROOT", ".")).resolve()
    state = root/"data"/"manager" if explicit_root else state_directory(root)
    event_db = root/DB_RELATIVE if explicit_root else Path(os.getenv("PROCURE_IQ_EVENTS_DB", str(root/DB_RELATIVE)))
    state.mkdir(parents=True, exist_ok=True)
    mode = auth_mode or ("local" if test_mode else "required")
    verifier = access_path or state/"access"/"access.json"
    if mode == "required" and access_path is None and not verifier.parent.exists():
        init_access(verifier.parent)
    access = Access(mode, verifier)
    ledger = Ledger(state/"ledger.sqlite3")
    calendar = CalendarReview(root/"datasets"/"india_market_calendar"/"v1")
    buying = BuyingEngine(ledger, calendar, root/"configs"/"manager_buying.json")
    settings = load_settings(root/"configs"/"live_events.yaml")
    app = FastAPI(title="ProcureIQ", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.manager_ledger = ledger
    app.state.access = access
    hosts = ["localhost", "127.0.0.1", "[::1]"] + (["testserver"] if test_mode else [])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
    telemetry = Telemetry()
    app.add_middleware(OperationsMiddleware, access=access, telemetry=telemetry, test_mode=test_mode)
    if not test_mode:
        configure_audit()

    @app.exception_handler(LedgerError)
    async def ledger_error(_request, exc):
        return JSONResponse({"detail": exc.message}, status_code=exc.status)

    @app.get("/health", include_in_schema=False)
    def health():
        return {"status":"ok","service":"procureiq","version":__version__}

    def core_status():
        checks={}
        def checked(name, fn):
            try:
                value=fn()
                checks[name]="verified"
                return value
            except (LedgerError, OSError, ValueError, sqlite3.Error, KeyError, TypeError):
                checks[name]="unavailable"
                return None
        checked("ledger",ledger.verify_journal)
        checked("buying_policy",lambda:load_policy(buying.policy_path))
        hotel=checked("hotel_catalog",buying.hotels)
        market=checked("market_snapshot",lambda:load_market(calendar.root,ledger._today()))
        calendar_data=checked("calendar",lambda:calendar.review(ledger._today()))
        if calendar_data is not None and not calendar_data["available"]:
            checks["calendar"]="unavailable"
        return checks,hotel,market

    @app.get("/ready", include_in_schema=False)
    def ready():
        checks,_,_=core_status()
        ok=all(v=="verified" for v in checks.values())
        return JSONResponse({"status":"ready" if ok else "not_ready","execution_authorized":False},
                            status_code=200 if ok else 503)

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        return PlainTextResponse(telemetry.render())

    @app.get("/api/v2/validation", include_in_schema=False)
    def validation():
        return reference(root/"datasets/validation/v1")

    @app.get("/api/v2/operations", include_in_schema=False)
    def operations():
        checks,hotel,market=core_status()
        ok=all(v=="verified" for v in checks.values())
        engines={"simulation":"available" if ok else "unavailable"}
        for mode in ("ml","advanced"):
            engines[mode]="unavailable"
            if ok:
                try:
                    buying.get_forecast(mode,market[0],hotel[0],ledger._today())
                    engines[mode]="available"
                except (LedgerError,OSError,ValueError,KeyError,TypeError):
                    pass
        event_status="unavailable"; fresh=0
        try:
            feed=live_signals("","predicthq",0,1,internal=True)
            event_status=feed.status
            fresh=sum(not p.stale and p.snapshot_status=="ok" for p in feed.providers)
        except LedgerError:
            pass
        return {"status":"ready" if ok else "not_ready","core":checks,"forecast_engines":engines,
                "events":{"status":event_status,"fresh_scopes":fresh,"configured_scopes":len(settings.cities)},
                "commercial_validated":False,"execution_authorized":False}

    def live_signals(city, provider, offset, limit, *, internal=False):
        if city and city not in settings.cities:
            raise LedgerError(404,"Unknown market.")
        try:
            return latest_live_feed(event_db, settings, city=city, provider=provider,
                                    offset=offset, limit=limit, internal=internal)
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
            raise LedgerError(503,"Event feed unavailable; calendar planning is still available.") from None

    static = Path(__file__).resolve().parents[1]/"ui"/"static"
    app.mount("/assets", StaticFiles(directory=static), name="assets")

    @app.get("/", include_in_schema=False)
    @app.get("/manager", include_in_schema=False)
    def home():
        return FileResponse(static/"manager.html", media_type="text/html")

    app.include_router(router(ledger, calendar, buying, live_signals))
    return app
