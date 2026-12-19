
"""Phase 7 bootstrap API; no procurement endpoints are exposed yet."""

from fastapi import FastAPI
from pydantic import BaseModel

from procure_iq import __version__


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    phase: int
    planner_available: bool


app = FastAPI(title="ProcureIQ", version=__version__)


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Process liveness only; never imply the planner is ready."""
    return HealthResponse(
        status="ok",
        service="procure-iq",
        version=__version__,
        phase=7,
        planner_available=False,
    )
