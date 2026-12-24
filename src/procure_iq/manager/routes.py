"""Same-origin, role-protected simulation endpoints."""
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, field_validator

from .ledger import CITIES, Ledger, LedgerError, MAX_UNITS
from .calendar import range_end
from .performance import performance_report
from .explanations import Narrator
from .hotels import PROVENANCE
from . import opportunities as h3

Money = Annotated[StrictStr, Field(min_length=1, max_length=13, pattern=r"^(0|[1-9][0-9]{0,9})(\.[0-9]{1,2})?$")]
ReqID = Annotated[StrictStr, Field(pattern=r"^[A-Za-z0-9_-]{16,64}$")]
LotID = Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{32}$")]
Units = Annotated[StrictInt, Field(ge=1,le=MAX_UNITS)]
Version = Annotated[StrictInt, Field(ge=1,le=20000)]
City = Literal["Bengaluru","Mumbai","Delhi","Hyderabad","Chennai","Kolkata","Pune",
    "Goa","Jaipur","Ahmedabad","Kochi","Lucknow","Chandigarh","Indore","Bhubaneswar"]


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: ReqID


class Initialize(Command):
    budget: Money


class LotCommand(Command):
    version: Version
    reason: Annotated[StrictStr,Field(min_length=1,max_length=180)]


class Price(LotCommand):
    ask: Money


class Settlement(LotCommand):
    units: Units
    unit_revenue: Money
    fees: Money


Horizon = Literal["weekly","monthly","quarterly","yearly"]
RiskProfile = Literal["conservative","balanced","aggressive"]


class GeneratePlan(Command):
    budget: Money
    horizon: Horizon
    minimum_lead_days: Annotated[StrictInt,Field(ge=0,le=365)] = 0
    focus_date: date | None = None
    city: City | Literal["all"] = "all"
    profile: RiskProfile = "balanced"
    forecast_mode: Literal["simulation","ml","advanced"] = "simulation"
    event_sensitivity: StrictBool = False
    supplier_strategy: StrictBool = False


class ApprovePlan(Command):
    confirmed: StrictBool

    @field_validator("confirmed")
    @classmethod
    def must_confirm(cls, value):
        if not value:raise ValueError("Explicit simulation approval required.")
        return value


def router(ledger: Ledger, calendar_review, buying, live_signals):
    api=APIRouter(prefix="/api/v2",tags=["Manager simulation"])
    narrator=Narrator()
    def execute(request,action,command,lot_id=None):
        data=command.model_dump(mode="json",exclude={"request_id"})
        if lot_id is not None:
            data["lot_id"]=lot_id
        return ledger.execute(action,data,request.state.role,command.request_id)

    @api.get("/summary")
    def summary(request:Request):
        return ledger.summary()|{"role":request.state.role,
                                "can_manage":request.state.role in ("planner","local"),
                                "markets":list(CITIES),"groq_enabled":narrator.enabled}

    @api.get("/verify")
    def verify():
        return ledger.verify_journal()

    @api.get("/inventory")
    def inventory(limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0,le=20000),
                  status:Literal["all","active","closed"]="all",
                  product_type:Literal["all","hotel","flight"]="all"):
        return ledger.inventory(limit,offset,status,product_type)

    @api.get("/audit")
    def audit(limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0,le=20000),
              action:Literal["all","initialize","purchase","price_adjustment","settle_sale","expire"]="all"):
        return ledger.audit(limit,offset,action)

    @api.get("/calendar")
    def calendar(horizon:Literal["weekly","monthly","quarterly","yearly"]="monthly",
                 city:City|Literal["all"]="all"):
        return calendar_review.review(ledger._today(),horizon,city)

    @api.get("/market-context")
    def market_context(horizon:Horizon="monthly",city:City|Literal["all"]="all"):
        return buying.context(horizon,city)

    @api.get("/live-context")
    def live_context(horizon:Horizon="monthly",city:City|Literal["all"]="all",
                     offset:int=Query(0,ge=0,le=10000),limit:int=Query(12,ge=1,le=50)):
        # A single internally bounded verified provider snapshot, then filter.
        feed=live_signals("" if city=="all" else city,"predicthq",0,10000,internal=True)
        today=ledger._today(); end=range_end(today,horizon)
        matching=[r for r in feed.records if r.starts<end and r.ends>=today]
        matching.sort(key=lambda r:(r.stale,r.priority!="event_review",r.starts,r.city,r.source_id))
        events=[r for r in matching if not r.stale and r.priority=="event_review"]
        return {"status":feed.status,"snapshot_scopes":[p.model_dump(mode="json") for p in feed.providers],
                "fresh_successful_scopes":sum(not p.stale and p.snapshot_status=="ok" for p in feed.providers),
                "review_cities":sorted({r.city for r in events}),"fresh_review_count":len(events),
                "total":len(matching),"truncated":feed.total>len(feed.records),"offset":offset,"limit":limit,
                "records":[r.model_dump(mode="json") for r in matching[offset:offset+limit]],
                "provider_horizon_note":"Provider coverage is bounded (configured 45-day search and pagination); no completeness guarantee.",
                "execution_authorized":False,"forecasts_modified":False}

    @api.get("/signals")
    def signals(horizon:Horizon="monthly",city:City|Literal["all"]="all",
                offset:int=Query(0,ge=0,le=10000),limit:int=Query(8,ge=1,le=50)):
        """One manager event stream, with verified provenance and honest coverage."""
        today=ledger._today(); end=range_end(today,horizon)
        calendar=calendar_review.review(today,horizon,city)
        events=[]; flagged=set(); fresh_scopes=0; scopes=15 if city=="all" else 1
        for item in calendar["events"]:
            local=item["scope"]!="national_calendar"
            if local: flagged.update(item["markets"])
            events.append({"title":item["event"],"city":item["city"],"starts":item["start_date"],
                "ends":item["end_date"],"status":item["date_status"],"source":item["source"],
                "source_url":item["source_url"],"kind":"calendar","priority":local,
                "precision":item["precision"],"stale":False})
        live_status="unavailable"; truncated=False
        try:
            feed=live_signals("" if city=="all" else city,"predicthq",0,10000,internal=True)
            live_status=feed.status
            fresh_scopes=sum(not p.stale and p.snapshot_status=="ok" for p in feed.providers)
            scopes=len(feed.providers); truncated=feed.total>len(feed.records)
            for r in feed.records:
                if not (r.starts<end and r.ends>=today):continue
                high=not r.stale and r.priority=="event_review"
                if high:flagged.add(r.city)
                events.append({"title":r.title,"city":r.city,"starts":r.starts.isoformat(),
                    "ends":r.ends.isoformat(),"source":"PredictHQ","source_url":r.source_reference,
                    "kind":"provider","status":"priority" if high else "monitor",
                    "priority":high,"precision":"day","stale":r.stale})
        except LedgerError:
            pass
        events.sort(key=lambda x:(x["stale"],not x["priority"],x["starts"],x["city"],x["title"]))
        return {"as_of":today.isoformat(),"end_exclusive":end.isoformat(),"horizon":horizon,"city":city,
                "calendar_available":calendar["available"],"calendar_coverage_warning":calendar.get("coverage_warning",False),
                "live_status":live_status,"fresh_scopes":fresh_scopes,"scopes":scopes,
                "total":len(events),"offset":offset,"limit":limit,"records":events[offset:offset+limit],
                "event_cities":sorted(flagged),"truncated":truncated,
                "execution_authorized":False,"forecasts_modified":False}

    @api.get("/performance")
    def performance(city:City|Literal["all"]="all",product_type:Literal["all","hotel","flight"]="all",
                    offset:int=Query(0,ge=0,le=20000),limit:int=Query(20,ge=1,le=50)):
        return performance_report(ledger,city,product_type,offset,limit)

    @api.get("/hotel-catalog")
    def hotel_catalog():
        digest,rows=buying.hotels()
        return {"catalog_hash":digest,"count":len(rows),"provenance":PROVENANCE,"records":rows}

    @api.get("/buying/plans/{plan_id}")
    def get_plan(plan_id:LotID):
        return buying.get(plan_id)

    @api.post("/buying/plans/{plan_id}/explain")
    def explain_plan(request:Request,plan_id:LotID,command:Command):
        if request.state.role not in ("planner","local"):raise LedgerError(403,"Planner role required.")
        return narrator.explain(buying.get(plan_id))

    @api.post("/buying/plans",status_code=201)
    def generate_plan(request:Request,command:GeneratePlan):
        if request.state.role not in ("planner","local"):raise LedgerError(403,"Planner role required.")
        # Provider snapshots are read server-side; no provider values accepted
        # from the client. Opt-in H3 sensitivity is separate from H2 predictions.
        today=ledger._today(); end=range_end(today,command.horizon)
        events=[]; feed=None
        try:
            feed=live_signals("" if command.city=="all" else command.city,"predicthq",0,10000,internal=True)
            for r in feed.records:
                if r.stale or r.priority!="event_review" or r.starts>=end or r.ends<today:continue
                events.append({"event":r.title,"markets":[r.city],"start_date":r.starts.isoformat(),
                    "end_date":r.ends.isoformat(),"date_status":"provider_reported","scope":"local_provider",
                    "precision":"day","source":"PredictHQ","source_url":r.source_reference})
        except LedgerError:
            pass
        return buying.generate(command.budget,command.horizon,command.minimum_lead_days,
                               command.city,command.profile,request.state.role,command.request_id,
                               command.focus_date.isoformat() if command.focus_date else None,events,command.forecast_mode,
                               command.event_sensitivity,h3.snapshot(feed,ledger.clock(),today,end,command.city) if command.event_sensitivity else None, command.supplier_strategy)

    @api.post("/buying/plans/{plan_id}/approve",status_code=201)
    def approve_plan(request:Request,plan_id:LotID,command:ApprovePlan):
        if request.state.role not in ("planner","local"):raise LedgerError(403,"Planner role required.")
        plan=buying.get(plan_id)
        evidence=None
        if plan["inputs"].get("event_sensitivity") and not plan["approval"]:
            city=plan["inputs"]["city"]; today=ledger._today()
            try:feed=live_signals("" if city=="all" else city,"predicthq",0,10000,internal=True)
            except LedgerError:feed=None
            evidence=h3.snapshot(feed,ledger.clock(),today,range_end(today,plan["inputs"]["horizon"]),city)
        return buying.approve(plan_id,request.state.role,command.request_id,evidence)

    @api.post("/budget",status_code=201)
    def budget(request:Request, command:Initialize):
        return execute(request,"initialize",command)

    @api.post("/inventory/{lot_id}/price")
    def price(request:Request, lot_id:LotID, command:Price):
        return execute(request,"price_adjustment",command,lot_id)

    @api.post("/inventory/{lot_id}/settlements")
    def settle(request:Request, lot_id:LotID, command:Settlement):
        return execute(request,"settle_sale",command,lot_id)

    @api.post("/inventory/{lot_id}/expire")
    def expire(request:Request, lot_id:LotID, command:LotCommand):
        return execute(request,"expire",command,lot_id)
    return api
