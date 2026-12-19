"""Phase 12 same-origin local dashboard and versioned simulation-only HTTP API."""
from datetime import date
import os
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from procure_iq import __version__
from procure_iq.agents.event_scout.contracts import EventView
from procure_iq.agents.live_feed.contracts import LiveView
from procure_iq.explain.decisions import OpportunityExplanation
from procure_iq.api.schemas import ForecastView, OpportunityPage, PlanRequest, PlanView, ReplayName, ReplayView
from procure_iq.api.service import ArtifactService, ServiceError
from procure_iq.api.access import Access
from procure_iq.api.operations import OperationsMiddleware, Telemetry, configure_audit


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    phase: int
    planner_available: bool


def health() -> HealthResponse:
    """Process liveness only; readiness is checked separately by /api/v1/status."""
    return HealthResponse(status="ok", service="procure-iq", version=__version__,
                          phase=12, planner_available=False)


def create_app(root: Path | None = None, *, test_mode: bool = False,
               auth_mode: str | None = None, access_path: Path | None = None) -> FastAPI:
    runs = os.getenv("PROCURE_IQ_RUNS_DIR") if root is None else None
    service = ArtifactService(root or Path(os.getenv("PROCURE_IQ_ROOT", ".")), Path(runs) if runs else None)
    mode = auth_mode or ("local" if test_mode else os.getenv("PROCURE_IQ_AUTH_MODE","local"))
    api = FastAPI(title="ProcureIQ", version=__version__,
                  description="Local historical simulation; no purchase or supplier execution endpoints.",
                  docs_url=None if mode=="required" else "/docs",
                  redoc_url=None if mode=="required" else "/redoc")
    api.state.artifacts = service
    hosts = ["localhost", "127.0.0.1", "[::1]"]
    if test_mode:
        hosts.append("testserver")
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    access = Access(mode, access_path or Path(os.getenv("PROCURE_IQ_ACCESS_FILE",
                                                         str(service.root/".private/access.json"))))
    telemetry = Telemetry()
    api.state.telemetry = telemetry
    api.state.access = access
    if not test_mode:
        configure_audit()
    api.add_middleware(OperationsMiddleware, access=access, telemetry=telemetry, test_mode=test_mode)

    @api.exception_handler(ServiceError)
    async def service_error(_request, exc):
        return JSONResponse({"detail": exc.message}, status_code=exc.status)

    api.add_api_route("/health", health, methods=["GET"], response_model=HealthResponse)

    @api.get("/api/v1/status")
    def status(request: Request):
        result = service.status()
        result["access_mode"] = access.mode
        result["role"] = request.state.role
        result["can_generate"] = request.state.role in ("local","planner")
        return result

    @api.get("/ready", include_in_schema=False)
    def readiness():
        try:
            ready = bool(service.status()["planner_available"])
            if ready:
                import tempfile
                target = service.safe(service.runs)
                target.mkdir(parents=True, exist_ok=True)
                # Verify actual writable run storage using a temporary file.
                with tempfile.TemporaryFile(dir=target):
                    pass
        except (ServiceError, OSError, ValueError, KeyError):
            ready = False
        return JSONResponse({"status":"ready" if ready else "not_ready",
                             "execution_authorized":False},status_code=200 if ready else 503)

    @api.get("/metrics", include_in_schema=False)
    def metrics():
        return PlainTextResponse(telemetry.render(),media_type="text/plain; version=0.0.4")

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
