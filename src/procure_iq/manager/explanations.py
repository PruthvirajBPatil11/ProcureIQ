"""Evidence-grounded explanations, with an optional bounded Groq editor.

The language model selects wording/order, never amounts, claims, or purchases.
Only template variants and public/context categories leave the application.
"""
from datetime import date
from calendar import month_abbr
import json
import os
from threading import Lock
from time import monotonic
from urllib.request import Request, build_opener, HTTPRedirectHandler

from .ledger import LedgerError

DEFAULT_MODEL="llama-3.3-70b-versatile"
MODELS={DEFAULT_MODEL,"openai/gpt-oss-20b","openai/gpt-oss-120b"}
ENDPOINT="https://api.groq.com/openai/v1/chat/completions"
SECTIONS=("season","festival","economics","risk")
STATUS={"published_schedule":"published schedule","official_holiday_calendar":"official holiday calendar",
        "fixed_date_rule":"fixed calendar date","recurring_window":"estimated recurring window",
        "moon_dependent_calendar":"date to verify","tentative_schedule":"tentative schedule","provider_reported":"fresh provider report, verify schedule"}


def attach_context(c, calendar, live_events=()):
    service=date.fromisoformat(c["service_date"])
    seasons=[r for r in calendar["seasonality"] if r["city"]==c["city"] and int(r["month"])==service.month]
    c["season_context"]={k:seasons[0][k] for k in ("month_name","visit_guidance","guidance_scope",
        "guidance_source","guidance_url","guidance_note","recommended_months","domestic_air_arrival_index")} if seasons else None
    nearby=[]
    for event in [*calendar["events"],*live_events]:
        if c["city"] not in event["markets"]:continue
        start,end=map(date.fromisoformat,(event["start_date"],event["end_date"]))
        if start<=service<=end:rel="overlapping"; order=0
        elif 0<(start-service).days<=3 or 0<(service-end).days<=3:rel="within three days"; order=1
        elif (start.year,start.month)==(service.year,service.month):rel="same month, different date"; order=2
        else:continue
        nearby.append((order,event["scope"]=="national_calendar",event["precision"]!="day",abs((start-service).days),event["event"],event|{"relation":rel}))
    nearby.sort(key=lambda item:item[:-1])
    c["festival_context"]=[x[-1] for x in nearby[:4]]
    c["event_context"]=[f'{e["event"]} ({e["date_status"]})' for e in c["festival_context"]]


def rupees(paise):
    # Exact integer-paise formatting, no arithmetic by the language model.
    r, p=divmod(abs(paise),100)
    s=str(r)
    if len(s)>3:
        tail=s[-3:];s=s[:-3];parts=[]
        while s:parts.insert(0,s[-2:]);s=s[:-2]
        s=",".join(parts+[tail])
    return ("-" if paise<0 else "")+"₹"+s+f".{p:02d}"


def _month_window(months):
    months=set(months)
    if not months:return "not documented"
    if len(months)==12:return "all year"
    starts=[m for m in months if (m-2)%12+1 not in months]
    if len(starts)==1:
        start=starts[0];end=start
        while end%12+1 in months:end=end%12+1
        return month_abbr[start] if start==end else f"{month_abbr[start]}–{month_abbr[end]}"
    return ", ".join(month_abbr[m] for m in sorted(months))


def wording(c,style=0,order=SECTIONS):
    s=c.get("season_context")
    idx=c["proxy_index"]
    scope="city air arrivals" if c["product_type"]=="hotel" else "route passenger traffic"
    comparison="above" if idx>100 else "below"
    delta=f"{abs(idx-100):.1f}% {comparison} average" if idx!=100 else "at average"
    index=f"The historical {scope} index is {idx:.1f} (100 = usual average; {delta})."
    if s:
        guidance=("falls within" if s["visit_guidance"]=="recommended_window" else
                  "falls outside" if s["visit_guidance"]=="outside_documented_window" else "has no confirmed match to")
        window=_month_window(s.get("recommended_months",[]))
        scope_label={"state_market":"state/destination","state_proxy":"state-level","city_mentioned":"city-mentioned","city":"city-level"}.get(s["guidance_scope"],"regional")
        season=f'{s["month_name"]} {guidance} the recommended travel season for {c["city"]} ({window}), based on {scope_label} visitor guidance from {s["guidance_source"]}.'
        if s["visit_guidance"]=="outside_documented_window":season+=" Outside the suggested travel season does not mean low demand."
    else:season="No verified month-specific tourism guidance was available."
    season=(season+" "+index if style==0 else index+" "+season)+" This is a travel proxy, not property occupancy or a flight-booking forecast."
    events=[]
    for e in c.get("festival_context",[]):
        label=STATUS.get(e["date_status"],e["date_status"].replace("_"," "))
        dates=e["start_date"] if e["start_date"]==e["end_date"] else e["start_date"]+" to "+e["end_date"]
        scope="national calendar; local celebration not confirmed" if e["scope"]=="national_calendar" else "live provider event" if e["scope"]=="local_provider" else f'{e["scope"].replace("_"," ")} calendar'
        events.append(f'{e["event"]} ({dates}; {label}; {e["relation"]}; {scope}).')
    festival=(" ".join(events)+" Review potential demand before buying; event-driven demand increases have not been measured or added to the forecast." if events else
              "No matching festival or event was found near this date in the available sources. Other events may exist.")
    ml=c.get("ml_forecast")
    if ml:
        flags=ml["features"]
        used=[name for key,name in (("local_exact_event","local dated festival"),("national_exact_event","national calendar date"),("uncertain_event_window","uncertain festival window")) if flags[key]]
        festival=((" ".join(events)+" ") if events else "") + ("ML uses these overlapping calendar categories: "+", ".join(used)+". " if used else "No overlapping calendar category was used by ML. ") + "Festival effects were learned from synthetic bookings, not actual festival sales. Live provider alerts are review-only."
    advanced=c.get("history_forecast")
    if advanced:
        used=[label for value,label in zip(advanced["calendar_flags"],("local dated festival","national calendar date","estimated festival window"),strict=True) if value]
        festival=((" ".join(events)+" ") if events else "")+("The model used "+", ".join(used)+". " if used else "No overlapping calendar category was used. ")+"Event effects are learned from synthetic history; the latest live alerts are for review only."
        season+=" The advanced model uses calendar month, weekday and archived product-level booking/search patterns; the published passenger index is separate context, not a historical training feature."
    adjustment=c.get("event_sensitivity")
    if advanced and adjustment:
        match=adjustment["matched_event"]
        if match and adjustment["uplift_pct"]:
            festival=festival.replace("the latest live alerts are for review only.","live provider alerts are not measured demand.")
            festival+=f" Optional event sensitivity: {match['title']} (provider rank {match['rank']}/100, retrieved {match['retrieved_at']}) adds at most {adjustment['uplift_pct']}% assumed demand to favorable scenarios only. It is not a trained or validated uplift; prices and adverse scenarios are unchanged."
        elif match:
            festival+=" The provider event overlaps a calendar category already used by ML, so no extra uplift is added."
        else:festival+=" Event sensitivity found no qualifying date-matched signal; no uplift was applied."
    q=c["units"];sold=c["expected_sold_units"];cost=rupees(c["unit_cost_paise"]);total=rupees(c["capital_paise"]);profit=rupees(c["expected_contribution_paise"])
    net_low,net_high=map(rupees,c["modeled_net_price_range_paise"])
    economics=(f"Buy {q} units at {cost} each ({total} total). Across 20 assumed scenarios, the model averages {sold:g} sold units and {profit} net contribution."
        if style==0 else f"The {q}-unit lot costs {total} ({cost} each). Across 20 simulated cases, average sales are {sold:g} units and average net contribution is {profit}.")
    economics+=f" Modeled net selling price spans {net_low}–{net_high}; all offer numbers are simulated."
    if ml:
        a,b,d=ml["gross_demand_units"]
        price=rupees(ml["gross_selling_price_paise"][1])
        cancel=ml["cancellation_share"][1]*100
        economics+=f" ML predicts gross demand P10/P50/P90 of {a:.1f}/{b:.1f}/{d:.1f} units, median cancellation {cancel:.1f}%, and median gross selling price {price} per unit. These are synthetic-trained estimates before feedback, fees and cancellation adjustments. They are not verified sales forecasts. The optimizer also retains two adverse simulator stress cases."
    if advanced:
        a,b,d=advanced["remaining_requests"];price=rupees(advanced["final_retail_price_paise"][1]);cancel=advanced["cycle_cancellation_share"][1]*100
        economics+=f" History-based ML estimates additional gross requests: {a:.1f}/{b:.1f}/{d:.1f} (low/median/high). Median selling price {price}; full-cycle cancellation proxy {cancel:.1f}%. Uses {advanced['history_observation_count']} prior same-lead observations, latest {advanced['history_latest_observation']} ({advanced['history_age_days']} days old); closest supported lead at or below the decision lead is {advanced['lead_bucket_days']} days. Buy price is a modeled median, not a confirmed quote."
    risk=f'Worst modeled loss on this lot: {rupees(c["worst_position_loss_paise"])}. The portfolio is checked against its budget, concentration and modeled downside limits. Actual losses can exceed these scenarios.'
    if advanced:risk+=f" Estimated probability of a future sold-out/blocked-demand observation: {advanced['future_sold_out_probability']*100:.1f}% (synthetic-trained, not live availability). Two adverse policy stresses are included; actual joint risk is unknown."
    if c.get("opportunity"):
        op=c["opportunity"]
        risk+=f" Opportunity rank {op['rank']} uses modeled risk-adjusted return, archival scarcity and an availability penalty. Historical headroom is not current supplier inventory; no supplier quote is confirmed."
    strategy=c.get("purchase_strategy")
    if strategy:
        q=c["supplier_quote"]; wait=strategy["wait"]
        economics+=f" Mock supplier quote: {q['available_units']} available units, minimum {q['minimum_units']}, step {q['lot_step']}; expires {q['expires_at']} UTC. Recommended gross asking price {rupees(c['ask_paise'])} per unit ({strategy['price_factor_pct']}% of adjusted reference), from three modeled price alternatives. Unsold stock has zero recovery; selling prices include the existing fee assumption."
        risk+=f" Stand-alone no-event acquisition ceiling: {rupees(strategy['max_acquisition_paise'])} per unit. Above this threshold the modeled lot fails a risk or economic check. Price response and mock availability are assumed, not calibrated."
        if wait["status"]=="comparison":
            risk+=f" Waiting until {wait['review_date']} would have full-lot availability, price ceiling and budget feasibility in {wait['available_scenarios']}/20 assumed cases, with modeled expected contribution {rupees(wait['expected_contribution_paise'])} versus {rupees(strategy['buy_now']['expected_contribution_paise'])} now. Buy-now candidate under this policy, not a guarantee."
        else:risk+=" No later pre-service buying window is available in this comparison."
    if adjustment and adjustment["uplift_pct"]:
        base=sum(min(q,d)*v-c["capital_paise"] for d,v in zip(adjustment["no_event_demand"],c["net_prices"],strict=True))//20
        risk+=f" Same lot without the provider-event uplift: {rupees(base)} modeled expected contribution."
    learning=c.get("learning",{})
    if learning.get("demand_pct",100)<100 or learning.get("net_price_pct",100)<100:
        risk+=f' Prior completed simulated purchases reduced demand to {learning["demand_pct"]}% and price to {learning["net_price_pct"]}% of baseline.'
    if c.get("hotel"):risk+=" This demo is not connected to the named hotel and has no verified TBO contract; confirm inventory and rates independently."
    parts={"season":season,"festival":festival,"economics":economics,"risk":risk}
    return [{"section":k,"text":parts[k]} for k in order]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def _request(payload,key):
    req=Request(ENDPOINT,data=json.dumps(payload).encode(),headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"},method="POST")
    with build_opener(NoRedirect()).open(req,timeout=8) as resp:
        data=resp.read(65_537)
    if len(data)>65_536:raise ValueError("response too large")
    return json.loads(json.loads(data)["choices"][0]["message"]["content"])


class Narrator:
    def __init__(self,requester=_request):
        self.requester=requester;self.lock=Lock();self.last=-100.0;self.cache={}

    @property
    def enabled(self):
        key=os.getenv("GROQ_API_KEY","")
        return bool(key and len(key)<=512 and key.isascii() and key.isprintable() and not any(c.isspace() for c in key)
                    and os.getenv("GROQ_MODEL",DEFAULT_MODEL) in MODELS)

    def explain(self,plan,use_groq=True):
        rows=plan["positions"]
        if plan.get("model_version") not in ("manager-named-hotels-v4","manager-quantile-v1","manager-history-quantile-v2"):
            return {"mode":"legacy","rows":[],"note":"Generate a fresh plan for source-backed explanations."}
        default={"mode":"verified_plain_language","rows":[{"key":c["key"],"sections":wording(c)} for c in rows]}
        if not use_groq or not self.enabled or not rows:return default
        if not self.lock.acquire(blocking=False):return default
        try:
            cached=self.cache.get(plan["plan_hash"])
            if cached:return cached
            now=monotonic()
            if now-self.last<10:return default
            self.last=now
            # No manager budget, prices, lot sizes, purchase history, keys, real
            # commercial data, or untrusted live-provider text in this prompt.
            public=[{"id":i,"kind":c["product_type"],"season_guidance":(c.get("season_context") or {}).get("visit_guidance","unknown"),
                     "event_relations":[e["relation"] for e in c.get("festival_context",[])]} for i,c in enumerate(rows)]
            payload={"model":os.getenv("GROQ_MODEL",DEFAULT_MODEL),"temperature":0,
                "max_completion_tokens":1500,"response_format":{"type":"json_object"},
                "messages":[{"role":"system","content":"You are a plain-language editor for a procurement dashboard. Choose a simple presentation for each row, never give advice or generate financial facts. Return JSON only: {\"rows\":[{\"id\":0,\"style\":0,\"order\":[\"season\",\"festival\",\"economics\",\"risk\"]}]}. Style 0 starts with buy quantity, style 1 starts with lot cost. Put economics first unless seasonal/event context is the clearest lead. Each order must include all four sections exactly once; risk last. Return each id exactly once."},
                            {"role":"user","content":json.dumps(public)}]}
            reply=self.requester(payload,os.environ["GROQ_API_KEY"])
            if set(reply)!={"rows"} or not isinstance(reply["rows"],list) or len(reply["rows"])!=len(rows):raise ValueError()
            selected={}
            for x in reply["rows"]:
                if set(x)!={"id","style","order"} or type(x["id"]) is not int or not 0<=x["id"]<len(rows) or x["id"] in selected or type(x["style"]) is not int or x["style"] not in (0,1):
                    raise ValueError()
                if not isinstance(x["order"],list) or len(x["order"])!=4 or set(x["order"])!=set(SECTIONS) or x["order"][-1]!="risk":raise ValueError()
                selected[x["id"]]=x
            result={"mode":"groq_edited_verified_facts","rows":[{"key":c["key"],"sections":wording(c,selected[i]["style"],selected[i]["order"])} for i,c in enumerate(rows)]}
            if len(self.cache)>=32:self.cache.clear()
            self.cache[plan["plan_hash"]]=result
            return result
        except Exception:
            # No provider error payload or secret is exposed/logged.
            return default
        finally:self.lock.release()
