"""H4: mock quote, per-lot price search and conditional buy/wait comparison."""
from datetime import date, timedelta
from . import opportunities as h3
from . import suppliers

VERSION="h4-quote-timing-price-v1"
PRICE_FACTORS=(95,100,105)
ELASTICITY_TENTHS=12
WAIT_MARGIN_BP=200  # prefer now unless waiting improves objective by >2% of today's capital


def metrics(profits,penalty):
    tail=(sum(sorted((max(0,-p) for p in profits),reverse=True)[:2])+1)//2
    mean=sum(profits)//20
    # Exact integer twice-objective for all supported penalties (0.5,1,2).
    return {"expected_contribution_paise":mean,"cvar_paise":tail,
            "objective_twice_paise":2*mean-int(2*penalty)*tail}


def profits(demand,net,units,cost):
    return [min(units,d)*r-units*cost for d,r in zip(demand,net,strict=True)]


def price_offer(c,pct,fees):
    # Gross recommended ask includes the earlier feedback price haircut.
    reference=max(1,c["ask_paise"]*c.get("learning",{}).get("net_price_pct",100)//100)
    ask=max(1,reference*pct//100)
    factor=1000-ELASTICITY_TENTHS*(pct-100)
    def demand_at_price(values):
        # A lower price cannot improve either designated stress case.
        return [d*min(factor,1000)//1000 if i<2 else d*factor//1000 for i,d in enumerate(values)]
    # Net price scenarios already account for fees; apply the relative price
    # action once, capped at the new ask less fees and never improve stress revenue.
    net=[min(v*pct//100,ask*(100-fees)//100,v if i<2 else v*pct//100)
         for i,v in enumerate(c["net_prices"])]
    result=c|{"ask_paise":ask,"demand":demand_at_price(c["demand"]),"net_prices":net}
    if "event_sensitivity" in c:
        result["event_sensitivity"]=c["event_sensitivity"]|{"no_event_demand":demand_at_price(c["event_sensitivity"]["no_event_demand"])}
    return result


def ceiling(o,budget,p,profile):
    """Maximum integer unit acquisition cost satisfying stand-alone no-event
    economics, lot exposure and CVaR. Not a real negotiated supplier price."""
    units=o["units"];penalty=p["risk_profiles"][profile]["penalty"]
    limit=budget*p["risk_profiles"][profile]["limit_pct"]//100
    cap=min(budget*p[k]//100 for k in ("city_cap_pct","supplier_cap_pct","type_cap_pct"))
    base=h3.no_event_position(o)["demand"]
    receipts=[min(units,d)*v for d,v in zip(base,o["net_prices"],strict=True)]
    def good(cost):
        result=metrics([r-units*cost for r in receipts],penalty)
        return result["objective_twice_paise"]>0 and result["cvar_paise"]<=limit
    low,high=0,min(cap//units,sum(receipts)//(20*units))
    while low<high:
        mid=(low+high+1)//2
        if good(mid):low=mid
        else:high=mid-1
    return low if good(low) else 0


def wait_comparison(o,budget,p,profile,today,max_price):
    """Conditional wait policy for the SAME lot. No future quote/label is used.
    The manager would recheck supply, cash and constraints, not reserve today."""
    lead=(date.fromisoformat(o["service_date"])-today).days
    if lead<=1:
        return {"status":"no_wait_window","review_date":None,"available_scenarios":0,
                "expected_contribution_paise":None,"cvar_paise":None,"objective_twice_paise":None}
    days=min(lead-1,1 if lead<=7 else 3 if lead<=30 else 7 if lead<=90 else 14)
    cap=min(budget*p[k]//100 for k in ("city_cap_pct","supplier_cap_pct","type_cap_pct"))
    q=o["supplier_quote"];vals=[];feasible_count=0
    # Joint stresses: scarce stock/high cost downside; no purchase if full lot
    # cannot be acquired. Foregone profit is shown via the now-vs-wait difference.
    for i,(d,v) in enumerate(zip(o["demand"],o["net_prices"],strict=True)):
        cost_pct,stock_pct=(112,40) if i<5 else (105,70) if i<12 else (97,100)
        cost=(q["unit_cost_paise"]*cost_pct+99)//100
        enough=o["units"]<=q["available_units"]*stock_pct//100 and cost*o["units"]<=cap and cost<=max_price
        feasible_count+=int(enough)
        vals.append(min(o["units"],d)*v-o["units"]*cost if enough else 0)
    result=metrics(vals,p["risk_profiles"][profile]["penalty"])
    return {"status":"comparison","review_date":(today+timedelta(days=days)).isoformat(),
            "available_scenarios":feasible_count,**result}


def review_options(catalog,budget,profile,p,today,as_of,adapter):
    """Choose one price per feasible lot, then apply the timing gate.
    Every surviving size remains available to the portfolio optimizer."""
    penalty=p["risk_profiles"][profile]["penalty"]
    limit=budget*p["risk_profiles"][profile]["limit_pct"]//100
    cap=min(budget*p[k]//100 for k in ("city_cap_pct","supplier_cap_pct","type_cap_pct"))
    options=[]; deferred=[]; counts={"quoted_products":0,"unquoted_products":0,"lot_size_rejected":0,
        "economic_rejected":0,"wait_lots":0,"buy_now_lots":0}
    for c in catalog:
        if c["lead_days"]<=0:
            counts["unquoted_products"]+=1;continue
        q=suppliers.verified_quote(adapter,c,as_of)
        if q is None:counts["unquoted_products"]+=1;continue
        counts["quoted_products"]+=1
        for n in p["lot_sizes"]:
            capital=q["unit_cost_paise"]*n
            if not suppliers.feasible(q,n) or capital>cap:
                counts["lot_size_rejected"]+=1;continue
            trials=[]; eligible=[]
            for pct in PRICE_FACTORS:
                o=price_offer(c,pct,p["fees_pct"])|{"unit_cost_paise":q["unit_cost_paise"],"units":n,
                    "capital_paise":capital,"supplier_quote":q}
                o["scenario_profits_paise"]=profits(o["demand"],o["net_prices"],n,q["unit_cost_paise"])
                m=metrics(o["scenario_profits_paise"],penalty)
                baseline=metrics(h3.no_event_position(o)["scenario_profits_paise"],penalty)
                ok=(m["objective_twice_paise"]>0 and baseline["objective_twice_paise"]>0 and
                    baseline["cvar_paise"]<=limit and m["cvar_paise"]<=limit)
                trial={"price_factor_pct":pct,"ask_paise":o["ask_paise"],
                    "expected_sold_units":round(sum(min(n,d) for d in o["demand"])/20,2),
                    **m,"eligible":ok}
                trials.append(trial)
                if ok:eligible.append((trial,o))
            if not eligible:counts["economic_rejected"]+=1;continue
            # Prefer the baseline price on ties. Price choice is per lot, not
            # joint optimization of cross-product substitution.
            trial,o=max(eligible,key=lambda x:(x[0]["objective_twice_paise"],-abs(x[0]["price_factor_pct"]-100),-x[0]["ask_paise"]))
            max_price=ceiling(o,budget,p,profile)
            if q["unit_cost_paise"]>max_price:
                counts["economic_rejected"]+=1;continue
            wait=wait_comparison(o,budget,p,profile,today,max_price)
            # A wait alternative exceeding the stand-alone risk limit is not
            # preferred. Capital is not committed by the wait recommendation.
            wait_better=(wait["status"]=="comparison" and wait["cvar_paise"]<=limit
                and (wait["objective_twice_paise"]-trial["objective_twice_paise"])*10000>2*WAIT_MARGIN_BP*capital)
            strategy={"version":VERSION,"decision":"wait_review" if wait_better else "buy_now_candidate",
                "price_factor_pct":trial["price_factor_pct"],"recommended_ask_paise":o["ask_paise"],
                "max_acquisition_paise":max_price,"quote_expires_at":q["expires_at"],
                "price_trials":trials,"buy_now":{k:trial[k] for k in ("expected_contribution_paise","cvar_paise","objective_twice_paise")},
                "wait":wait,"calibrated":False,"execution_authorized":False}
            o["purchase_strategy"]=strategy
            if wait_better:
                counts["wait_lots"]+=1
                deferred.append({"key":o["key"],"product":o["product"],"city":o["city"],"service_date":o["service_date"],
                    "units":n,"unit_cost_paise":q["unit_cost_paise"],"recommended_ask_paise":o["ask_paise"],
                    "buy_now":strategy["buy_now"],"wait":wait,"review_date":wait["review_date"]})
            else:counts["buy_now_lots"]+=1;options.append(o)
    deferred.sort(key=lambda x:(-(x["wait"]["objective_twice_paise"]-x["buy_now"]["objective_twice_paise"]),x["key"],x["units"]))
    # Only one review row per product; no watchlist rows are purchasable.
    seen=set(); watch=[]
    for d in deferred:
        if d["key"] not in seen:seen.add(d["key"]);watch.append(d)
    return options,{"counts":counts,"deferred_product_count":len(watch),"watchlist":watch[:12]}
