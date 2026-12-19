"""Phase 11 same-origin local dashboard and versioned simulation-only HTTP API."""
from datetime import date
import os
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from procure_iq import __version__
from procure_iq.agents.event_scout.contracts import EventView
from procure_iq.agents.live_feed.contracts import LiveView
from procure_iq.explain.decisions import OpportunityExplanation
from procure_iq.api.schemas import ForecastView, OpportunityPage, PlanRequest, PlanView, ReplayName, ReplayView
from procure_iq.api.service import ArtifactService, ServiceError


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    phase: int
    planner_available: bool


def health() -> HealthResponse:
    """Process liveness only; readiness is checked separately by /api/v1/status."""
    return HealthResponse(status="ok", service="procure-iq", version=__version__,
                          phase=11, planner_available=False)


def create_app(root: Path | None = None, *, test_mode: bool = False) -> FastAPI:
    runs = os.getenv("PROCURE_IQ_RUNS_DIR") if root is None else None
    service = ArtifactService(root or Path(os.getenv("PROCURE_IQ_ROOT", ".")), Path(runs) if runs else None)
    api = FastAPI(title="ProcureIQ", version=__version__,
                  description="Local historical simulation; no purchase or supplier execution endpoints.")
    api.state.artifacts = service
    hosts = ["localhost", "127.0.0.1", "[::1]"]
    if test_mode:
        hosts.append("testserver")
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @api.middleware("http")
    async def local_security(request: Request, call_next):
        if request.method == "POST":
            origin = request.headers.get("origin")
            own = f"{request.url.scheme}://{request.url.netloc}"
            if origin and origin != own:
                return JSONResponse({"detail": "Cross-origin simulation requests are refused."}, status_code=403)
            if request.headers.get("content-type", "").split(";")[0].lower() != "application/json":
                return JSONResponse({"detail": "Use application/json."}, status_code=415)
            length = request.headers.get("content-length")
            if length is None or not length.isdigit() or int(length) > 4096:
                return JSONResponse({"detail": "A bounded JSON body is required."}, status_code=413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        if request.url.path not in ("/docs", "/redoc", "/docs/oauth2-redirect"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self'; "
                "img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        return response

    @api.exception_handler(ServiceError)
    async def service_error(_request, exc):
        return JSONResponse({"detail": exc.message}, status_code=exc.status)

    api.add_api_route("/health", health, methods=["GET"], response_model=HealthResponse)

    @api.get("/api/v1/status")
    def status():
        return service.status()

    @api.get("/api/v1/opportunities", response_model=OpportunityPage)
    def opportunities(as_of: date, product_type: Literal["all", "hotel", "flight"] = "all",
                      city: str = Query(default="", max_length=80),
                      disposition: Literal["all", "qualified", "screened_out"] = "qualified",
                      offset: int = Query(default=0, ge=0, le=10000),
                      limit: int = Query(default=15, ge=1, le=100)):
        return service.opportunities(as_of, product_type, city, disposition, offset, limit)

    @api.get("/api/v1/forecasts", response_model=ForecastView)
    def forecasts(row_id: str = Query(min_length=1, max_length=140)):
        return service.forecast(row_id)

    @api.get("/api/v1/explanations/opportunity", response_model=OpportunityExplanation)
    def explanation(row_id: str = Query(min_length=1, max_length=140)):
        return service.opportunity_explanation(row_id)

    @api.get("/api/v1/plans/{run_id}", response_model=PlanView)
    def plan(run_id: str):
        return service.plan(run_id)

    @api.post("/api/v1/plans", response_model=PlanView, status_code=201)
    def generate(request: PlanRequest):
        return service.generate(request)

    @api.get("/api/v1/plans/{run_id}/playbook.pdf")
    def playbook(run_id: str):
        return FileResponse(service.pdf(run_id), media_type="application/pdf",
                            filename=f"procureiq-{run_id}-playbook.pdf")

    @api.get("/api/v1/live-events", response_model=LiveView)
    def live_events(city: str = Query(default="",max_length=80),
                    provider: Literal["all","weather","predicthq"] = "all",
                    offset: int = Query(default=0,ge=0,le=10000),
                    limit: int = Query(default=25,ge=1,le=100)):
        return service.live_signals(city,provider,offset,limit)

    @api.get("/api/v1/events", response_model=EventView)
    def event_watchlist(as_of: date):
        return service.events(as_of)

    @api.get("/api/v1/replays/{scenario}", response_model=ReplayView)
    def replay(scenario: ReplayName):
        return service.replay(scenario)

    static = Path(__file__).resolve().parents[1]/"ui"/"static"
    api.mount("/assets", StaticFiles(directory=static), name="assets")

    @api.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(static/"index.html", media_type="text/html")

    return api


app = create_app()
