"""Four-horizon simulated INR procurement. Monthly proxies are not demand labels.

Shared scenarios, integer lots and exact audit. No live trading, no USD conversion.
"""
from collections import defaultdict
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from threading import Lock
from uuid import uuid4

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from .calendar import range_end
from .ledger import (CITIES, Ledger, LedgerError, canonical, money, stamp)
from .market import signal_context, month_windows
from .performance import learning_snapshot, adjust_offer
from .hotels import load_hotels, PROVENANCE
from .explanations import attach_context, wording
from .forecast import VERSION as ML_VERSION, load_forecast, scenario_offer, PROVENANCE as ML_PROVENANCE

from . import advanced_forecast as h2
from . import opportunities as h3
from . import purchase_strategy as h4
from . import suppliers
from . import portfolio as h5

MODEL_VERSION = "manager-named-hotels-v4"
MODEL_VERSIONS = {"simulation":MODEL_VERSION,"ml":ML_VERSION,"advanced":h2.VERSION}
SCENARIOS = 20
TAIL = 2


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


def _require(condition):
    if not condition:raise ValueError("Invalid policy")


def load_policy(path):
    # A versioned fixed, closed policy interface: unsupported configuration fails closed.
    try:
        raw=path.read_bytes()
        p=json.loads(raw)
        _require(p["version"]==1 and p["currency"]=="INR")
        _require(p["lot_sizes"]==[5,10,20] and p["max_positions"]==12)
        _require(p["risk_profiles"]=={"conservative":{"limit_pct":5,"penalty":2},
            "balanced":{"limit_pct":10,"penalty":1},"aggressive":{"limit_pct":20,"penalty":0.5}})
        _require(all(type(p[k]) is int and 1<=p[k]<=100 for k in
            ("city_cap_pct","supplier_cap_pct","type_cap_pct","fees_pct","lead_spread_pct_per_30_days",
             "lead_spread_max_pct","solver_time_seconds")))
        _require(p["solver_time_seconds"]<=10 and p["fees_pct"]<=10)
        for k in ("hotel_cost_rupees","flight_cost_rupees","gross_quote_markup_pct",
                  "base_addressable_units","proxy_clamp_pct"):
            a,b=p[k]; _require(type(a) is type(b) is int and 0<a<=b<=10000)
        for k in ("scenario_demand_factors_pct","scenario_price_factors_pct","scenario_cancellation_pct"):
            _require(len(p[k])==SCENARIOS and all(type(x) is int and 0<=x<=200 for x in p[k]))
        _require(max(p["scenario_cancellation_pct"])<=100)
        return p,sha256(raw).hexdigest()
    except (OSError,ValueError,KeyError,TypeError):
        raise LedgerError(503,"Buying policy missing or invalid.") from None


def _stable_int(key,low,high):
    return low+int(sha256(key.encode()).hexdigest()[:12],16)%(high-low+1)


def candidates(today, horizon, lead, city, p, city_idx, routes, existing, cohorts=None,
               focus_date=None, hotels=None, events=(), forecast=None, event_records=()):
    end=range_end(today,horizon)
    advanced=forecast is not None and forecast.get("version")==h2.VERSION
    start=today+timedelta(days=max(lead,1) if advanced else lead)
    out=[]
    if start>=end:return out
    if hotels is None:
        # Explicit callers (including the API) supply the verified catalog.
        from pathlib import Path
        _,hotels=load_hotels(Path(__file__).resolve().parents[3]/"datasets/hotel_catalog/v1")
    bycity=defaultdict(list)
    for hotel in hotels:bycity[hotel["city"]].append(hotel)
    if focus_date is not None:
        selected=date.fromisoformat(focus_date)
        if not start<=selected<end:raise LedgerError(422,"Event date is outside the selected buying period.")
    for dest in CITIES:
        if city!="all" and dest!=city:continue
        dates=set()
        if focus_date is not None:
            dates.add(selected)
        elif advanced and horizon=="weekly":
            dates.update(start+timedelta(days=i) for i in range((end-start).days))
        else:
            # One representative date and up to one distinct date-aligned calendar event
            # per market/month. Approximate month windows do not create exact dates.
            for a,b in month_windows(start,end):
                representative=min(max(a,a.replace(day=15)),b-timedelta(days=1))
                dates.add(representative)
                eligible=[]
                for event in events:
                    if dest not in event["markets"] or event["precision"]!="day":continue
                    if event["date_status"] not in ("published_schedule","official_holiday_calendar","fixed_date_rule"):continue
                    event_day=date.fromisoformat(event["start_date"])
                    if a<=event_day<b and event_day!=representative:
                        eligible.append((event["scope"]=="national_calendar",event_day,event["event"]))
                if eligible:dates.add(min(eligible)[1])
                if advanced:dates.update(h3.event_dates(event_records,dest,a,b,today))
        for service in sorted(dates):
            scope=[("hotel",None,city_idx.get((dest,service.month)),hotel) for hotel in bycity[dest]]
            possible=[(origin, values[service.month]) for (origin,d),values in routes.items()
                      if d==dest and service.month in values]
            possible.sort(key=lambda item:(-item[1][1],item[0]))
            scope += [("flight",origin,index,None) for origin,(index,_) in possible[:2]]
            for kind,origin,index,hotel in scope:
                if index is None:continue
                group=f"{kind}|{origin or ''}|{dest}|{service.isoformat()}"
                key=group+("|"+hotel["hotel_id"] if hotel else "")
                if group in existing or key in existing:continue
                # All three hotel alternatives share one city/date demand proxy;
                # the solver may choose only one, not count that proxy three times.
                supplier=(f"Simulated: {hotel['hotel_name']}" if hotel else
                          f"Simulation Flight {dest} "+str(_stable_int(key+"supplier",1,3)))
                cost=_stable_int(key+"cost",*p[kind+"_cost_rupees"])*100
                base=_stable_int(group+"units",*p["base_addressable_units"])
                quote=cost*_stable_int(key+"markup",*p["gross_quote_markup_pct"])//100
                factor=max(p["proxy_clamp_pct"][0],min(p["proxy_clamp_pct"][1],round(index)))
                base=base*factor//100
                days=(service-today).days
                spread=min(p["lead_spread_max_pct"],days//30*p["lead_spread_pct_per_30_days"])
                demands=[];prices=[]
                for df,pf,cancel in zip(p["scenario_demand_factors_pct"],p["scenario_price_factors_pct"],p["scenario_cancellation_pct"],strict=True):
                    df=max(0,df-spread if df<100 else df+spread)
                    demand=base*df*(100-cancel)//10000
                    price=quote*max(0,pf-spread if pf<100 else pf+spread)//100
                    demands.append(demand);prices.append(price*(100-p["fees_pct"])//100)
                out.append({"key":key,"choice_group":group,"product_type":kind,"city":dest,"origin":origin,"supplier":supplier,
                    "product":(hotel["hotel_name"]+" · room-night" if hotel else f"Simulated {origin} → {dest} seat"),
                    "service_date":service.isoformat(),"lead_days":days,"unit_cost_paise":cost,
                    "ask_paise":quote,"proxy_index":index,"demand":demands,"net_prices":prices,
                    **({"hotel":hotel,"offer_provenance":PROVENANCE} if hotel else {})})
    if forecast is not None:
        if advanced:
            out=[v for c in out if (v:=h2.scenario_offer(c,forecast,p,events,today)) is not None]
        else:
            out=[scenario_offer(c,forecast,p,events) for c in out]
    return [adjust_offer(c,cohorts) for c in out] if cohorts is not None else out


def make_options(catalog, budget, p):
    options=[]
    for c in catalog:
        for n in p["lot_sizes"]:
            capital=c["unit_cost_paise"]*n
            if capital>min(budget*p[k]//100 for k in ("city_cap_pct","supplier_cap_pct","type_cap_pct")):continue
            profits=[min(n,d)*v-capital for d,v in zip(c["demand"],c["net_prices"],strict=True)]
            if sum(profits)<=0:continue
            options.append({**c,"units":n,"capital_paise":capital,"scenario_profits_paise":profits})
    return options


def screened_options(catalog,budget,profile,policy,event_records=None,today=None):
    if event_records is not None:
        catalog=[h3.adjust(c,event_records,today) for c in catalog]
    options=make_options(catalog,budget,policy)
    # No lot is admitted solely on speculative event upside.
    if event_records is not None:
        options=[o for o in options if sum(h3.no_event_position(o)["scenario_profits_paise"])>0]
    return h3.rank_options(options,policy["risk_profiles"][profile]["penalty"])


def audit(positions, budget, profile, p):
    groups=defaultdict(int); keys=set(); profits=[0]*SCENARIOS; cost=0
    if len(positions)>p["max_positions"]:raise ValueError("Position count")
    for c in positions:
        if c.get("choice_group",c["key"]) in keys or c["units"] not in p["lot_sizes"]:raise ValueError("Lot uniqueness")
        keys.add(c.get("choice_group",c["key"]))
        capital=c["units"]*c["unit_cost_paise"]
        if capital!=c["capital_paise"]:raise ValueError("Capital mismatch")
        vals=[min(c["units"],d)*v-capital for d,v in zip(c["demand"],c["net_prices"],strict=True)]
        if len(vals)!=SCENARIOS or vals!=c["scenario_profits_paise"] or sum(vals)<=0:raise ValueError("Scenario mismatch")
        cost+=capital
        for k,field in (("city_cap_pct","city"),("supplier_cap_pct","supplier"),("type_cap_pct","product_type")):
            groups[k,c[field]]+=capital
            if groups[k,c[field]]>budget*p[k]//100:raise ValueError("Exposure cap")
        profits=[a+b for a,b in zip(profits,vals,strict=True)]
    limit=budget*p["risk_profiles"][profile]["limit_pct"]//100
    loss_tail=sum(sorted((max(0,-x) for x in profits),reverse=True)[:TAIL])
    if cost>budget or loss_tail>limit*TAIL:raise ValueError("Budget/risk cap")
    cvar=(loss_tail+TAIL-1)//TAIL
    expected=sum(profits)//SCENARIOS
    return {"capital_paise":cost,"remaining_budget_paise":budget-cost,
            "expected_contribution_paise":expected,"cvar_paise":cvar,"risk_limit_paise":limit,
            "worst_loss_paise":max(0,-min(profits)),"scenario_profits_paise":profits,
            "position_count":len(positions),"exposure":[{"group":k,"name":v,"capital_paise":n,
                "limit_paise":budget*p[k]//100} for (k,v),n in sorted(groups.items())],
            "objective_paise":expected-p["risk_profiles"][profile]["penalty"]*cvar}


def optimize(options,budget,profile,p):
    empty=audit([],budget,profile,p)
    if not options:return [],empty,"no_eligible_options"
    # Same multiple-choice CVaR MILP formulation as Phase 6, adapted to the
    # native INR integer-paise offer contract. Money scaled by budget for HiGHS.
    n=len(options); eta=n; z=n+1
    vals=[];rows=[];cols=[];upper=[]
    def constraint(items,cap):
        r=len(upper);upper.append(cap)
        for c,v in items:
            if v:rows.append(r);cols.append(c);vals.append(v)
    capitals=[o["capital_paise"]/budget for o in options]
    constraint(enumerate(capitals),1)
    constraint(((i,1) for i in range(n)),p["max_positions"])
    bykey=defaultdict(list); groups=defaultdict(list)
    for i,o in enumerate(options):
        bykey[o.get("choice_group",o["key"])].append(i)
        for k,field in (("city_cap_pct","city"),("supplier_cap_pct","supplier"),("type_cap_pct","product_type")):
            groups[k,o[field]].append(i)
    for indexes in bykey.values():constraint(((i,1) for i in indexes),1)
    for (k,_),indexes in groups.items():constraint(((i,capitals[i]) for i in indexes),p[k]/100)
    for s in range(SCENARIOS):
        constraint([(i,-c["scenario_profits_paise"][s]/budget) for i,c in enumerate(options)]+[(eta,-1),(z+s,-1)],0)
    constraint([(eta,1)]+[(z+s,1/TAIL) for s in range(SCENARIOS)],p["risk_profiles"][profile]["limit_pct"]/100)
    penalty=p["risk_profiles"][profile]["penalty"]
    objective=np.array([-sum(c["scenario_profits_paise"])/SCENARIOS/budget for c in options]+[penalty]+[penalty/TAIL]*SCENARIOS)
    matrix=coo_matrix((vals,(rows,cols)),shape=(len(upper),n+1+SCENARIOS)).tocsc()
    result=milp(objective,integrality=np.r_[np.ones(n),np.zeros(1+SCENARIOS)],bounds=Bounds(
        np.zeros(n+1+SCENARIOS),np.r_[np.ones(n),np.full(1+SCENARIOS,np.inf)]),
        constraints=LinearConstraint(matrix,-np.inf,upper),options={"time_limit":p["solver_time_seconds"],"mip_rel_gap":0.005})
    if result.status not in (0,1) or result.x is None or not np.all(np.isfinite(result.x[:n])) or np.max(np.abs(result.x[:n]-np.rint(result.x[:n])))>1e-5:
        return [],empty,"no_verified_solver_solution"
    chosen=[o for o,x in zip(options,result.x[:n],strict=True) if x>.5]
    try: metrics=audit(chosen,budget,profile,p)
    except ValueError:return [],empty,"exact_audit_rejected"
    if metrics["objective_paise"]<=0:return [],empty,"no_positive_risk_adjusted_plan"
    chosen.sort(key=lambda c:(c["service_date"],c["city"],c["key"]))
    return chosen,metrics,"optimal_within_gap" if result.status==0 else "time_limit_verified_feasible"


class BuyingEngine:
    def __init__(self, ledger, calendar, policy_path, supplier_adapter=None):
        self.ledger=ledger;self.calendar=calendar;self.policy_path=policy_path;self._solve_lock=Lock()
        self.supplier_adapter=supplier_adapter if supplier_adapter is not None else suppliers.MockSupplier()

    def hotels(self):
        return load_hotels(self.calendar.root.parent.parent/"hotel_catalog/v1")

    def forecast(self,market_hash):
        return load_forecast(self.calendar.root.parent.parent/"manager_forecast/v1",market_hash)

    def get_forecast(self,mode,market_hash,hotel_hash,today):
        if mode=="advanced":
            return h2.load_advanced(self.calendar.root.parent.parent/"manager_forecast/v2",market_hash,hotel_hash,today)
        return self.forecast(market_hash) if mode=="ml" else (None,None)

    def context(self,horizon,city):
        return signal_context(self.calendar.root,self.ledger._today(),horizon,city)[0]

    @staticmethod
    def snapshot(db):
        cash,_=Ledger._reconcile(db)
        seq=db.execute("SELECT COALESCE(MAX(seq),0) FROM journal").fetchone()[0]
        owned={f"{r['product_type']}|{r['origin'] or ''}|{r['city']}|{r['service_date']}"
               for r in db.execute("SELECT * FROM lots WHERE units>sold+expired")}
        return cash,seq,owned

    def generate(self, budget_s, horizon, lead, city, profile, actor, request_id, focus_date=None, live_events=(), forecast_mode="simulation", event_sensitivity=False, event_snapshot=None, supplier_strategy=False):
        if actor not in ("planner","local"):raise LedgerError(403,"Planner role required.")
        if forecast_mode not in MODEL_VERSIONS:raise LedgerError(422,"Invalid forecast engine.")
        if event_sensitivity and forecast_mode!="advanced":raise LedgerError(422,"Live event sensitivity requires History-based ML.")
        budget=money(budget_s)
        inputs={"budget_paise":budget,"horizon":horizon,"minimum_lead_days":lead,"city":city,"profile":profile}
        if focus_date is not None:inputs["focus_date"]=focus_date
        if forecast_mode!="simulation":inputs["forecast_mode"]=forecast_mode
        if event_sensitivity:inputs["event_sensitivity"]=True
        if supplier_strategy:inputs["supplier_strategy"]=True
        request_hash=digest(inputs)
        today=self.ledger._today()
        policy,policy_hash=load_policy(self.policy_path)
        with self.ledger.transaction() as db:
            prev=db.execute("SELECT payload,request_hash FROM buying_plans WHERE request_id=?",(request_id,)).fetchone()
            if prev:
                if prev["request_hash"]!=request_hash:raise LedgerError(409,"Plan request ID already used.")
                return self.read_plan(db,json.loads(prev["payload"])["plan_id"])
            cash,seq,owned=self.snapshot(db)
            if not cash["opening"] or budget>cash["cash"]:raise LedgerError(409,"Set opening budget and keep plan budget within available cash.")
            feedback=learning_snapshot(self.ledger,db,today,seq,stamp(self.ledger.clock()),forecast_mode)
            portfolio_snapshot=h5.capture(self.ledger,db,today,policy)
        if not self._solve_lock.acquire(blocking=False):raise LedgerError(429,"Another plan is being generated. Try again shortly.")
        try:
            context,city_index,route_index=signal_context(self.calendar.root,today,horizon,city)
            calendar=self.calendar.review(today,horizon,city)
            if not calendar["available"]:raise LedgerError(503,"Calendar verification failed.")
            hotel_hash, hotels=self.hotels()
            model_hash,forecast=self.get_forecast(forecast_mode,context["dataset_hash"],hotel_hash,today)
            event_snapshot=(event_snapshot or {"status":"unavailable","events":[],"excluded":{}}) if event_sensitivity else {"status":"disabled","events":[],"excluded":{}}
            event_records=event_snapshot["events"] if event_sensitivity else None
            catalog=candidates(today,horizon,lead,city,policy,city_index,route_index,owned,feedback["cohorts"],focus_date,hotels,calendar["events"],forecast,event_records or ())
            supplier_as_of=stamp(self.ledger.clock()) if supplier_strategy else None
            if supplier_strategy:
                options,best,supplier_review=self.strategy_options(catalog,budget,profile,policy,event_records,today,datetime.fromisoformat(supplier_as_of))
            else:
                options,best=screened_options(catalog,budget,profile,policy,event_records,today)
            positions,metrics,status=h5.solve(options,portfolio_snapshot,budget,profile,policy,audit)
            baseline=audit([h3.no_event_position(c) for c in positions],budget,profile,policy)
            if positions and event_sensitivity and baseline["objective_paise"]<=0:
                positions=[];metrics=audit([],budget,profile,policy);baseline=metrics
                status="no_positive_no_event_plan"
            portfolio_report=h5.report(portfolio_snapshot,positions,budget,profile,policy)
            for c in positions:
                attach_context(c,calendar,live_events)
                c["expected_contribution_paise"]=sum(c["scenario_profits_paise"])//SCENARIOS
                c["expected_sold_units"]=round(sum(min(c["units"],d) for d in c["demand"])/SCENARIOS,2)
                # Summaries of assumed scenarios, not calibrated prediction intervals.
                c["modeled_demand_range_units"]=[min(c["demand"]),max(c["demand"])]
                c["modeled_net_price_range_paise"]=[min(c["net_prices"]),max(c["net_prices"])]
                c["worst_position_loss_paise"]=max(0,-min(c["scenario_profits_paise"]))
                c["explanation"]=wording(c)
            body={"plan_id":uuid4().hex,"model_version":MODEL_VERSIONS[forecast_mode],"currency":"INR","as_of_ist":today.isoformat(),
                "generated_at":stamp(self.ledger.clock()),"inputs":inputs,"metrics":metrics,"positions":positions,
                "solver_status":status,"candidate_count":len(catalog),"eligible_option_count":len(options),
                "ledger_revision":seq,"available_cash_at_generation_paise":cash["cash"],"market_hash":context["dataset_hash"],"hotel_catalog_hash":hotel_hash,
                "snapshot_date":context["snapshot_date"],"policy_hash":policy_hash,"policy":policy,
                "end_exclusive":context["end_exclusive"],"commercial_forecast_validated":False,
                "opportunity_version":h3.VERSION,"opportunities":h3.shortlist(best,positions),"ranked_opportunity_count":len(best),
                "event_snapshot":event_snapshot,"event_snapshot_hash":h3.digest(event_snapshot["events"]),
                "no_event_same_lots":baseline,
                "learning_snapshot":{k:v for k,v in feedback.items() if k!="cohorts"},
                "execution_authorized":False,"risk_scope":"all existing open simulated holdings plus new plan",
                "portfolio_risk":portfolio_report,
                "provenance":h2.PROVENANCE if forecast_mode=="advanced" else ML_PROVENANCE if forecast_mode=="ml" else "synthetic INR offers and assumed joint scenarios; public passenger seasonality proxy"}
            if supplier_strategy:
                body.update(supplier_strategy_version=h4.VERSION,supplier_as_of=supplier_as_of,
                            supplier_review=supplier_review,supplier_quote_status="mock_only")
            if forecast_mode!="simulation":body["forecast_model_hash"]=model_hash
            body["plan_hash"]=digest(body)
            with self.ledger.transaction(write=True) as db:
                prev=db.execute("SELECT payload,request_hash FROM buying_plans WHERE request_id=?",(request_id,)).fetchone()
                if prev:
                    if prev["request_hash"]!=request_hash:raise LedgerError(409,"Plan request ID already used.")
                    return self.read_plan(db,json.loads(prev["payload"])["plan_id"])
                if self.snapshot(db)[1]!=seq or self.ledger._today()!=today:raise LedgerError(409,"Ledger changed. Generate a fresh plan.")
                if db.execute("SELECT COUNT(*) FROM buying_plans").fetchone()[0]>=1000:raise LedgerError(409,"Draft storage limit reached; archive before continuing.")
                if supplier_strategy and any(not suppliers.active(c["supplier_quote"],self.ledger.clock()) for c in positions):
                    raise LedgerError(409,"Mock quote expired while generating; regenerate.")
                db.execute("INSERT INTO buying_plans VALUES(?,?,?,?)",(body["plan_id"],request_id,request_hash,canonical(body)))
            return body
        finally:self._solve_lock.release()

    def strategy_options(self,catalog,budget,profile,policy,event_records,today,as_of):
        if event_records is not None:
            catalog=[h3.adjust(c,event_records,today) for c in catalog]
        try:
            options,review=h4.review_options(catalog,budget,profile,policy,today,as_of,self.supplier_adapter)
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError) as e:
            raise LedgerError(503,"Mock supplier quote verification failed.") from None
        options,best=h3.rank_options(options,policy["risk_profiles"][profile]["penalty"])
        return options,best,review

    def validate_live_quotes(self,positions,catalog):
        # Re-read the current quote using the original forecast offer, not the
        # price-adjusted selected option. A changed or expired quote is rejected.
        original={c["key"]:c for c in catalog}
        now=self.ledger.clock()
        try:
            for c in positions:
                q=c["supplier_quote"]
                if not suppliers.active(q,now) or suppliers.verified_quote(self.supplier_adapter,original[c["key"]],now)!=q:
                    raise ValueError("Quote changed")
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
            raise LedgerError(409,"Mock supplier quote changed or expired; regenerate the plan.") from None

    @staticmethod
    def read_plan(db,plan_id):
        row=db.execute("SELECT payload FROM buying_plans WHERE id=?",(plan_id,)).fetchone()
        if not row:raise LedgerError(404,"Plan not found.")
        try:
            plan=json.loads(row["payload"]); actual=plan.pop("plan_hash",None)
            if plan.get("plan_id")!=plan_id or digest(plan)!=actual:raise ValueError()
            return plan|{"plan_hash":actual}
        except (ValueError,TypeError,AttributeError):
            raise LedgerError(409,"Plan verification failed.") from None

    def get(self,plan_id):
        with self.ledger.transaction() as db:
            plan=self.read_plan(db,plan_id)
            row=db.execute("SELECT receipt FROM buying_approvals WHERE plan_id=?",(plan_id,)).fetchone()
            return plan|{"approval":json.loads(row["receipt"]) if row else None}

    def list(self):
        with self.ledger.transaction() as db:
            result=[]
            for row in db.execute("SELECT id FROM buying_plans ORDER BY rowid DESC LIMIT 30"):
                plan=self.read_plan(db,row["id"])
                result.append({k:plan[k] for k in ("plan_id","as_of_ist","inputs","metrics","solver_status")}|{
                    "approved":bool(db.execute("SELECT 1 FROM buying_approvals WHERE plan_id=?",(row["id"],)).fetchone())})
            return {"records":result}

    def approve(self,plan_id,actor,request_id,event_snapshot=None):
        if actor not in ("planner","local"):raise LedgerError(403,"Planner role required.")
        with self.ledger.transaction(write=True) as db:
            prior=db.execute("SELECT plan_id,receipt FROM buying_approvals WHERE request_id=? OR plan_id=?",
                             (request_id,plan_id)).fetchall()
            if prior:
                if len(prior)!=1 or prior[0]["plan_id"]!=plan_id:raise LedgerError(409,"Approval request ID already used.")
                return json.loads(prior[0]["receipt"])|{"replayed":True}
            plan=self.read_plan(db,plan_id); cash,seq,owned=self.snapshot(db)
            if plan["as_of_ist"]!=self.ledger._today().isoformat() or plan["ledger_revision"]!=seq:
                raise LedgerError(409,"Plan is stale; regenerate after date or ledger changes.")
            if plan.get("portfolio_risk",{}).get("version")!=h5.VERSION:
                raise LedgerError(409,"Portfolio risk policy changed; generate a fresh plan.")
            mode=plan["inputs"].get("forecast_mode","simulation")
            if mode not in MODEL_VERSIONS or plan["model_version"]!=MODEL_VERSIONS[mode]:raise LedgerError(409,"Plan model changed; generate a fresh plan.")
            feedback=learning_snapshot(self.ledger,db,self.ledger._today(),seq,stamp(self.ledger.clock()),mode)
            if plan.get("learning_snapshot")!={k:v for k,v in feedback.items() if k!="cohorts"}:
                raise LedgerError(409,"Performance evidence changed; generate a fresh plan.")
            policy,policy_hash=load_policy(self.policy_path)
            inputs=plan["inputs"]; budget=inputs["budget_paise"]; positions=plan["positions"]
            portfolio_snapshot=h5.capture(self.ledger,db,self.ledger._today(),policy)
            if not positions or plan["policy_hash"]!=policy_hash or plan["policy"]!=policy or budget>cash["cash"]:
                raise LedgerError(409,"Plan no longer eligible for approval.")
            context,ci,ri=signal_context(self.calendar.root,self.ledger._today(),inputs["horizon"],inputs["city"])
            if context["dataset_hash"]!=plan["market_hash"]:raise LedgerError(409,"Market snapshot changed; regenerate.")
            # Recreate the model offers from verified data and independently
            # verify every selected lot, not merely the hash or the client payload.
            hotel_hash,hotels=self.hotels()
            calendar=self.calendar.review(self.ledger._today(),inputs["horizon"],inputs["city"])
            if not calendar["available"] or hotel_hash!=plan.get("hotel_catalog_hash"):
                raise LedgerError(409,"Hotel catalog or calendar changed; regenerate.")
            model_hash,forecast=self.get_forecast(mode,context["dataset_hash"],hotel_hash,self.ledger._today())
            if mode!="simulation" and model_hash!=plan.get("forecast_model_hash"):
                raise LedgerError(409,"Forecast model changed; regenerate.")
            event_records=None
            if inputs.get("event_sensitivity"):
                saved=plan.get("event_snapshot",{}).get("events")
                if (event_snapshot is None or saved is None or
                    h3.digest(saved)!=plan.get("event_snapshot_hash") or
                    event_snapshot["events"]!=saved):
                    raise LedgerError(409,"Live event evidence changed or expired; regenerate the plan.")
                event_records=saved
            catalog=candidates(self.ledger._today(),inputs["horizon"],inputs["minimum_lead_days"],inputs["city"],policy,ci,ri,owned,feedback["cohorts"],inputs.get("focus_date"),hotels,calendar["events"],forecast,event_records or ())
            if inputs.get("supplier_strategy"):
                if plan.get("supplier_strategy_version")!=h4.VERSION or plan.get("opportunity_version")!=h3.VERSION:
                    raise LedgerError(409,"Supplier strategy changed; regenerate.")
                self.validate_live_quotes(positions,catalog)
                options,best,review=self.strategy_options(catalog,budget,inputs["profile"],policy,event_records,self.ledger._today(),datetime.fromisoformat(plan["supplier_as_of"]))
                if review!=plan.get("supplier_review"):raise LedgerError(409,"Supplier review changed; regenerate.")
            elif plan.get("opportunity_version")==h3.VERSION:
                options,best=screened_options(catalog,budget,inputs["profile"],policy,event_records,self.ledger._today())
            elif "opportunity_version" not in plan and event_records is None:
                options=make_options(catalog,budget,policy);best=[]
            else:raise LedgerError(409,"Opportunity policy changed; regenerate.")
            fresh={(o["key"],o["units"]):o for o in options}
            try:
                for c in positions:
                    expected=fresh[c["key"],c["units"]]
                    if any(c[k]!=v for k,v in expected.items()):raise ValueError("offer mismatch")
                metrics=audit(positions,budget,inputs["profile"],policy)
                if metrics!=plan["metrics"] or metrics["objective_paise"]<=0:raise ValueError("metrics")
                if h5.report(portfolio_snapshot,positions,budget,inputs["profile"],policy)!=plan["portfolio_risk"]:
                    raise ValueError("Portfolio snapshot or risk audit mismatch")
                if plan.get("opportunity_version")==h3.VERSION:
                    baseline=audit([h3.no_event_position(c) for c in positions],budget,inputs["profile"],policy)
                    if (baseline!=plan["no_event_same_lots"] or
                        baseline["objective_paise"]<=0 or
                        plan["opportunities"]!=h3.shortlist(best,positions) or
                        plan["ranked_opportunity_count"]!=len(best)):
                        raise ValueError("opportunity or counterfactual mismatch")
            except (ValueError,KeyError,TypeError):
                raise LedgerError(409,"Plan failed independent approval audit.") from None
            if db.execute("SELECT COUNT(*) FROM journal").fetchone()[0]+len(positions)>20_000:raise LedgerError(409,"Journal limit reached.")
            if inputs.get("supplier_strategy"):self.validate_live_quotes(positions,catalog)
            remaining=cash["cash"];lot_ids=[];now=stamp(self.ledger.clock())
            if inputs.get("supplier_strategy") and any(not suppliers.active(c["supplier_quote"],datetime.fromisoformat(now)) for c in positions):
                raise LedgerError(409,"Mock supplier quote expired; regenerate the plan.")
            for i,c in enumerate(positions):
                lot=uuid4().hex; reference=f"PLAN-{plan_id}-{i+1:02d}"
                detail={k:c[k] for k in ("product_type","city","origin","supplier","product","service_date","units","unit_cost_paise","ask_paise")}
                detail|={"reference":reference,"provenance":"optimized_simulated_purchase","plan_id":plan_id,"plan_hash":plan["plan_hash"]}
                if inputs.get("supplier_strategy"):
                    detail["supplier_quote"]=c["supplier_quote"]
                    detail["purchase_strategy_version"]=h4.VERSION
                db.execute("""INSERT INTO lots(id,reference,product_type,city,origin,supplier,product,
                    service_date,units,unit_cost,ask,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (lot,reference,c["product_type"],c["city"],c["origin"],c["supplier"],c["product"],
                     c["service_date"],c["units"],c["unit_cost_paise"],c["ask_paise"],now))
                delta=-c["capital_paise"];remaining+=delta
                rid=digest([plan_id,i])
                receipt={"action":"purchase","lot_id":lot,"request_id":rid,"currency":"INR","cash_delta_paise":delta,
                         "realized_delta_paise":0,"available_cash_paise":remaining,"execution_authorized":False}
                db.execute("""INSERT INTO journal(request_id,fingerprint,at,actor,action,lot_id,detail,
                             cash_delta,realized_delta,receipt) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                           (rid,digest(detail),now,actor,"purchase",lot,canonical(detail),delta,0,canonical(receipt)))
                lot_ids.append(lot)
            self.ledger._reconcile(db)
            receipt={"plan_id":plan_id,"plan_hash":plan["plan_hash"],"lot_ids":lot_ids,"capital_paise":metrics["capital_paise"],
                     "available_cash_paise":remaining,"currency":"INR","execution_authorized":False,
                     "portfolio_risk_hash":digest(plan["portfolio_risk"])}
            db.execute("INSERT INTO buying_approvals VALUES(?,?,?)",(plan_id,request_id,canonical(receipt)))
            return receipt|{"replayed":False}
