"""H6 offline, paired synthetic procurement replay. Never accesses manager state.

Decision inputs are separate from settlement labels. Cash returns only at
service+1; the held-out policies cannot use final outcomes to choose purchases.
"""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import json

import numpy as np

from . import advanced_forecast as h2, buying, opportunities as h3, portfolio as h5
from . import purchase_strategy as h4, suppliers
from .commercial_history import LEADS
from .history_binding import verify_binding
from .history_arrays import read_history
from .ledger import stamp

VERSION = "h6-paired-replay-v1"
FREEZE = date(2025, 7, 1)
SERVICE_START = date(2026, 7, 1)
SERVICE_END = date(2026, 10, 31)
STRIDE = 14
HORIZONS = {"yearly": 365, "quarterly": 90, "monthly": 30, "weekly": 7}
POLICIES = ("buy_none", "seasonal_greedy", "simulation", "history_ml")
BUDGET = 100_000_000  # INR 10 lakh, paise
PROFILE = "balanced"


def verified_inputs(history, model, market, hotels):
    manifest, products, dates, A, F, Y, Q, R = read_history(history, replay=True)
    m = json.loads((model / "manifest.json").read_text())
    binding = verify_binding(history, manifest, m)
    from .market import load_market
    from .hotels import load_hotels
    market_hash, _, _ = load_market(market, date.max)
    hotel_hash, _ = load_hotels(hotels)
    # Verify the full archive, then intentionally discard its future runtime
    # profiles. Only frozen trees, not post-freeze historical averages, are used.
    model_hash, artifact = h2.load_advanced(model, market_hash, hotel_hash, date.max)
    if date.fromisoformat(artifact["training_freeze"]) != FREEZE:
        raise ValueError("Unexpected training freeze; refuse to evaluate")
    artifact = {k: artifact[k] for k in ("models", "sold_out")}
    print(f"H1/H2 binding: {binding['mode']}", flush=True)
    return manifest | {"replay_binding": binding}, model_hash, artifact, products, dates, A, F, Y, Q, R


def history_profile(A, d, i, j, service, lead):
    if d < h2.WINDOW:
        raise ValueError("Insufficient point-in-time history")
    return {"values": A[d-h2.WINDOW:d, i, j].mean(axis=0, dtype=np.float64).tolist(),
            "count": h2.WINDOW,
            "latest_observation": (service-timedelta(days=lead+1)).isoformat()}


def seasonal_prediction(Y, d, i, j, lead):
    # Prior-year window +/-14 days, strictly limited to mature labels.
    stop = d-lead  # last allowed service index is stop-1 (label available at cut)
    start, end = max(0, d-365-14), min(stop, d-365+15)
    if end <= start:
        start, end = max(0, stop-28), stop
    if end <= start:
        raise ValueError("No mature seasonal history")
    return np.quantile(Y[start:end, i, j, :4], [.1,.5,.9], axis=0).T


class ArchiveQuote:
    """Read-only replay of the cheaper of two archived feasible-minimum quotes.
    The two quotes share a pool; never sum quantities or combine suppliers.
    """
    version = suppliers.VERSION

    def __init__(self, quotes, cutoff):
        self.quotes, self.cutoff = quotes, cutoff

    def quote(self, offer, as_of):
        if as_of.date() != self.cutoff:
            raise ValueError("Historical quote cutoff mismatch")
        entry = self.quotes.get(offer["key"])
        if entry is None:
            return None
        supplier, cost, available = entry
        fields = dict(provider="mock", version=self.version, product_key=offer["key"],
                      supplier=supplier, service_date=offer["service_date"], currency="INR",
                      unit_cost_paise=cost, available_units=available, minimum_units=5,
                      lot_step=5, issued_at=stamp(as_of),
                      expires_at=stamp(as_of+timedelta(minutes=30)),
                      provenance="simulated_quote_not_supplier_inventory")
        return suppliers.Quote(quote_id=suppliers._hash(fields), **fields)


def base_offer(product, service, lead, q, p):
    kind, origin, city = (product[k] for k in ("product_type","origin","city"))
    group = f"{kind}|{origin}|{city}|{service.isoformat()}"
    key = group + ("|"+product["product_id"] if kind == "hotel" else "")
    # Cheapest quote with a five-unit minimum, fixed before choosing quantities.
    feasible = [(int(q[2*i]), -int(q[2*i+1]), product["supplier_"+"ab"[i]])
                for i in range(2) if q[2*i+1]>=5]
    choice = min(feasible) if feasible else None
    quote = (choice[2], choice[0], -choice[1]) if choice else None
    c = {"key":key, "choice_group":group, "product_id":product["product_id"],
         "product_type":kind,"origin":origin or None,"city":city,
         "supplier":quote[0] if quote else product["supplier_a"],
         "product":product["display_name"],"service_date":service.isoformat(),"lead_days":lead}
    return c, quote


def simulation_offer(c, p):
    """Original runtime formula with neutral index 100 (archive was not known).
    Same deterministic base, markup and lead spread; no future passenger context.
    """
    key=c["key"]; group=c["choice_group"];lead=c["lead_days"]
    cost=buying._stable_int(key+"cost", *p[c["product_type"]+"_cost_rupees"])*100
    gross=cost*buying._stable_int(key+"markup",*p["gross_quote_markup_pct"])//100
    base=buying._stable_int(group+"units",*p["base_addressable_units"])
    spread=min(p["lead_spread_max_pct"],lead//30*p["lead_spread_pct_per_30_days"])
    demand=[]; net=[]
    for df,pf,cancel in zip(p["scenario_demand_factors_pct"],p["scenario_price_factors_pct"],p["scenario_cancellation_pct"],strict=True):
        df=max(0,df-spread if df<100 else df+spread)
        demand.append(base*df*(100-cancel)//10000)
        net.append(gross*max(0,pf-spread if pf<100 else pf+spread)//100*(100-p["fees_pct"])//100)
    return c|{"unit_cost_paise":cost,"ask_paise":gross,"demand":demand,"net_prices":net}


def catalogs(artifact, products, days, A, F, Y, Q, d, lead, p):
    service=days[d]; cutoff=service-timedelta(days=lead); j=LEADS.index(lead)
    if cutoff < FREEZE:
        raise ValueError("Decision before training freeze")
    result={k:[] for k in POLICIES[1:]}; quotes={}; diagnostics=[]
    for i,product in enumerate(products):
        c,q=base_offer(product,service,lead,Q[d,i,j],p)
        if q is not None:
            quotes[c["key"]]=q
        history=history_profile(A,d,i,j,service,lead)
        flags=F[d,i,j].tolist()
        x=h2.feature_row(c["product_type"]=="flight",service,lead,flags,history["values"])
        pred=h2.predict(artifact,x)
        seasonal=seasonal_prediction(Y,d,i,j,lead)
        sp={k:seasonal[n].tolist() for n,k in enumerate(h2.REG_TARGETS)}
        sp["sold_out_probability"]=0.0  # no classifier in seasonal baseline
        advanced=h2.scenario_from_prediction(c,pred,p,history,flags,lead,cutoff,product["product_id"])
        naive=h2.scenario_from_prediction(c,sp,p,history,flags,lead,cutoff,product["product_id"])
        sim=simulation_offer(c,p)
        result["history_ml"].append(advanced)
        result["seasonal_greedy"].append(naive)
        result["simulation"].append(sim)
        diagnostics.append((product["product_id"],pred["remaining_requests"][1],
                            sp["remaining_requests"][1],float(np.median(sim["demand"]))))
    return result, ArchiveQuote(quotes,cutoff), diagnostics


def settlement(position, outcome, fees, *, stress=False):
    """Hypothetical dedicated prepaid-channel settlement at service+1.

    Full-cycle cancellation share proxies remaining request cancellation.
    Markdown to observed final retail is assumed, no demand lift credited.
    Unsold units have zero salvage; no actual incremental market fill claimed.
    """
    demand, price, blocked = outcome
    if stress:
        demand=demand*h5.STRESS_DEMAND_PCT//100
        price=price*h5.STRESS_PRICE_PCT//100
    sold=min(position["units"],demand)
    proceeds=sold*min(position["ask_paise"],price)*(100-fees)//100
    return {"bought":position["units"],"sold":sold,"expired":position["units"]-sold,
            "capital":position["capital_paise"],"proceeds":proceeds,
            "contribution":proceeds-position["capital_paise"],
            "blocked_coverage_upper_bound":min(sold,blocked),
            "prebuy_stockout":int(demand>position["units"])}


class ReplayBook:
    def __init__(self, budget):
        self.initial=budget;self.cash=budget;self.open=[];self.seen=set()
        self.realized=0;self.peak_open=0;self.min_cash=budget;self.drawdown=0;self.peak_equity=budget
        self.results=defaultdict(Counter);self.status=Counter()
        self.trades=[]

    @property
    def outstanding(self):
        return sum(o["capital_paise"] for _,o in self.open)

    def check(self):
        if self.cash<0 or self.cash+self.outstanding!=self.initial+self.realized or self.outstanding>self.initial:
            raise ValueError("Replay cash/capital reconciliation")
        self.peak_open=max(self.peak_open,self.outstanding)
        self.min_cash=min(self.min_cash,self.cash)
        equity=self.cash+self.outstanding
        self.peak_equity=max(self.peak_equity,equity)
        self.drawdown=max(self.drawdown,self.peak_equity-equity)

    def settle_due(self, cutoff, lookup, p):
        remaining=[]
        # Settle by maturity; no future outcomes are requested or credited.
        for decision,o in sorted(self.open,key=lambda v:(v[1]["service_date"],v[1]["key"])):
            service=date.fromisoformat(o["service_date"])
            if service+timedelta(days=1)>cutoff:
                remaining.append((decision,o));continue
            outcome=lookup(o,cutoff)
            actual=settlement(o,outcome,p["fees_pct"])
            stress=settlement(o,outcome,p["fees_pct"],stress=True)
            self.cash+=actual["proceeds"];self.realized+=actual["contribution"]
            r=self.results[o["service_date"]];r.update(actual)
            r["stress_contribution"]+=stress["contribution"];r["stress_sold"]+=stress["sold"]
            self.trades.append({"decision":decision.isoformat(),"service_date":o["service_date"],
                                "settled_at":(service+timedelta(days=1)).isoformat(),
                                "product_id":o["product_id"],"supplier":o["supplier"],
                                "units":o["units"],"unit_cost_paise":o["unit_cost_paise"],
                                "ask_paise":o["ask_paise"],"scenario_expected_paise":sum(o["scenario_profits_paise"])//20,
                                **actual,"stress_contribution":stress["contribution"]})
        self.open=remaining;self.check()

    def snapshot(self, today, p):
        base=[0]*20;stress=[0]*20;exposure=defaultdict(int);groups=Counter()
        for decision,o in self.open:
            row=o|{"sold":0,"expired":0,"unit_cost":o["unit_cost_paise"],"ask":o["ask_paise"]}
            reason,n,s=h5.holding_scenarios(row,o,decision,today,p["fees_pct"])
            groups[reason]+=1
            base=[a+b for a,b in zip(base,n,strict=True)]
            stress=[a+b for a,b in zip(stress,s,strict=True)]
            for k in h5.group_keys(o):exposure[k]+=o["capital_paise"]
        return {"snapshot_hash":buying.digest([o["key"] for _,o in self.open]),"as_of_ist":today.isoformat(),
                "cash_paise":self.cash,"outstanding_paise":self.outstanding,"open_lot_count":len(self.open),
                "valuation_counts":dict(groups),"base":base,"stress":stress,"largest_stressed_holdings":[],
                "exposure":[{"group":g,"name":name,"capital_paise":v} for (g,name),v in sorted(exposure.items())]}

    def buy(self, today, positions, budget, p):
        keys=[o["choice_group"] for o in positions]
        if len(set(keys))!=len(keys) or self.seen.intersection(keys):
            raise ValueError("Duplicate service group")
        if positions:
            buying.audit(positions,budget,PROFILE,p)
            h5.report(self.snapshot(today,p),positions,budget,PROFILE,p)
        for o in positions:
            self.seen.add(o["choice_group"])
            self.cash-=o["capital_paise"];self.open.append((today,o))
        self.check()


def greedy(options,snapshot,budget,p):
    selected=[]
    if h5.breach(snapshot,budget,PROFILE,p):
        return [],"existing_portfolio_limit_breach"
    # Fixed small lots and deterministic expected ROI, no MILP.
    for o in sorted((v for v in options if v["units"]==5),
                    key=lambda v:(-sum(v["scenario_profits_paise"])/v["capital_paise"],v["key"])):
        trial=selected+[o]
        try:
            buying.audit(trial,budget,PROFILE,p)
            h5.report(snapshot,trial,budget,PROFILE,p)
        except ValueError:
            continue
        selected=trial
        if len(selected)==p["max_positions"]:break
    return selected,"greedy" if selected else "no_feasible_greedy_plan"


def choose(mode, catalog, adapter, book, cutoff, p):
    if mode=="buy_none":return [],"no_purchase_baseline",{}
    budget=min(book.cash,book.initial-book.outstanding)
    if budget<=0:return [],"no_available_capital",{}
    snap=book.snapshot(cutoff,p)
    if h5.breach(snap,budget,PROFILE,p):
        return [],"existing_portfolio_limit_breach",{}
    as_of=datetime.combine(cutoff,datetime.min.time(),timezone.utc)
    options,review=h4.review_options(catalog,budget,PROFILE,p,cutoff,as_of,adapter)
    ranked,_=h3.rank_options(options,p["risk_profiles"][PROFILE]["penalty"])
    if mode=="seasonal_greedy":positions,status=greedy(ranked,snap,budget,p)
    else:positions,_,status=h5.solve(ranked,snap,budget,PROFILE,p,buying.audit)
    return positions,status,review["counts"]


def summarize(book, common):
    rows=[]; total=Counter()
    for day,market in sorted(common.items()):
        r=book.results[day]; total.update(r)
        total.update(market)
        rows.append({"service_date":day,**market,
                     **{k:r[k] for k in ("bought","sold","expired","capital","proceeds","contribution","stress_contribution","stress_sold","blocked_coverage_upper_bound")}})
    def ratio(a,b):return round(a/b,6) if b else None
    # Outcome coverage measured on remaining net request proxy over the entire
    # common catalog, including not-selected products.
    fully_sold=sum(1 for t in book.trades if t["sold"]==t["units"])
    return {"cohorts":len(rows),"purchases":len(book.trades),"total_bought_units":total["bought"],
            "sold_units":total["sold"],"expired_units":total["expired"],
            "utilization":ratio(total["sold"],total["bought"]),
            "net_request_proxy":total["net_requests"],"prebuy_request_coverage":ratio(total["sold"],total["net_requests"]),
            "uncovered_request_proxy":total["net_requests"]-total["sold"],
            "market_rejected_requests":total["rejected_requests"],
            "blocked_coverage_upper_bound":total["blocked_coverage_upper_bound"],
            "fully_sold_lots":fully_sold,"prebuy_stockout_lots":total["prebuy_stockout"],
            "market_product_dates_with_rejections":total["product_dates_with_rejections"],"capital_turnover_paise":total["capital"],
            "net_receipts_paise":total["proceeds"],"contribution_paise":total["contribution"],
            "contribution_roi":ratio(total["contribution"],total["capital"]),
            "loss_cohorts":sum(r["contribution"]<0 for r in rows),
            "worst_cohort_paise":min(r["contribution"] for r in rows),
            "stress_fixed_trades_contribution_paise":total["stress_contribution"],
            "stress_fixed_trades_sold_units":total["stress_sold"],
            "stress_loss_cohorts":sum(r["stress_contribution"]<0 for r in rows),
            "worst_stress_cohort_paise":min(r["stress_contribution"] for r in rows),
            "peak_open_capital_paise":book.peak_open,"minimum_cash_paise":book.min_cash,
            "ending_cash_paise":book.cash,"max_cost_basis_equity_drawdown_paise":book.drawdown,
            "decision_statuses":dict(book.status),"cohort_results":rows,"trades":book.trades}


def run(root:Path, history:Path, model:Path, *, budget=BUDGET):
    if type(budget) is not int or not 100_000<=budget<=100_000_000_000:
        raise ValueError("Replay budget outside supported range")
    manifest,mhash,artifact,products,days,A,F,Y,Q,R=verified_inputs(
        history,model,root/"datasets/india_market_calendar/v1",root/"datasets/hotel_catalog/v1")
    p,policy_hash=buying.load_policy(root/"configs/manager_buying.json")
    p=p|{"solver_time_seconds":1}  # explicitly bounded replay; incumbent audited
    indices=[d for d,day in enumerate(days) if SERVICE_START<=day<=SERVICE_END and (day-SERVICE_START).days%STRIDE==0]
    if not indices or days[indices[0]]!=SERVICE_START or days[-1]<SERVICE_END:
        raise ValueError("Incomplete common held-out service window")
    product_index={v["product_id"]:i for i,v in enumerate(products)}
    date_index={v.isoformat():d for d,v in enumerate(days)}
    output={};audit_rows=[]
    for horizon,lead in HORIZONS.items():
        j=LEADS.index(lead)
        books={k:ReplayBook(budget) for k in POLICIES};common={};errors=[]
        def lookup(o,cutoff):
            service=date.fromisoformat(o["service_date"])
            if service+timedelta(days=1)>cutoff:
                raise ValueError("Unmatured settlement attempted")
            d=date_index[o["service_date"]];i=product_index[o["product_id"]]
            actual=Y[d,i,j]
            return (int(R[d,i,j,1]),int(round(float(actual[1])*100)),int(R[d,i,j,0]))
        for d in indices:
            service=days[d];cutoff=service-timedelta(days=lead)
            for book in books.values():book.settle_due(cutoff,lookup,p)
            offers,adapter,diagnostics=catalogs(artifact,products,days,A,F,Y,Q,d,lead,p)
            for mode,book in books.items():
                available=min(book.cash,book.initial-book.outstanding)
                positions,status,review=choose(mode,offers.get(mode,[]),adapter,book,cutoff,p)
                book.buy(cutoff,positions,available,p);book.status[status]+=1
                audit_rows.append({"horizon":horizon,"policy":mode,"cutoff":cutoff.isoformat(),
                                   "service_date":service.isoformat(),"status":status,"budget_paise":available,
                                   "selected_lots":len(positions),"capital_paise":sum(o["capital_paise"] for o in positions),
                                   "review_counts":review})
            # Outcomes are collected only in a later settlement/evaluation pass,
            # not exposed to any chooser. Diagnostics kept as forecast-only rows.
            errors.append((d,diagnostics))
        final_cutoff=days[indices[-1]]+timedelta(days=1)
        for book in books.values():book.settle_due(final_cutoff,lookup,p)
        drift={"first_half":[],"second_half":[]}
        for n,(d,diagnostics) in enumerate(errors):
            common[days[d].isoformat()]={"net_requests":0,"rejected_requests":0,"product_dates_with_rejections":0}
            market=common[days[d].isoformat()]
            for pid,ml,seasonal,sim in diagnostics:
                i=product_index[pid];y=Y[d,i,j]
                net,_,blocked=lookup({"product_id":pid,"service_date":days[d].isoformat()},final_cutoff)
                market["net_requests"]+=net;market["rejected_requests"]+=blocked
                market["product_dates_with_rejections"]+=int(blocked>0)
                drift["first_half" if n<len(errors)//2 else "second_half"].append(
                    [abs(ml-float(y[0])),abs(seasonal-float(y[0])),abs(sim-net),float(y[0])])
        results={mode:summarize(book,common) for mode,book in books.items()}
        output[horizon]={"lead_days":lead,"decision_start":(days[indices[0]]-timedelta(days=lead)).isoformat(),
                         "decision_end":(days[indices[-1]]-timedelta(days=lead)).isoformat(),
                         "strategies":results,
                         "paired_ml_minus_baselines_paise":{mode:[a["contribution"]-b["contribution"] for a,b in zip(
                             results["history_ml"]["cohort_results"],results[mode]["cohort_results"],strict=True)]
                             for mode in POLICIES[:-1]},
                         "drift":{k:dict(zip(("ml_gross_mae","seasonal_gross_mae","simulation_net_mae","actual_gross_mean"),
                                               np.mean(v,axis=0).round(6).tolist(),strict=True)) for k,v in drift.items()}}
        output[horizon]["paired_ml_comparison"]={}
        for mode,deltas in output[horizon]["paired_ml_minus_baselines_paise"].items():
            output[horizon]["paired_ml_comparison"][mode]={"difference_paise":sum(deltas),
                "ml_wins":sum(x>0 for x in deltas),"ties":sum(x==0 for x in deltas),"ml_losses":sum(x<0 for x in deltas)}
        print(f"{horizon}: "+", ".join(f"{k}={v['contribution_paise']/100:,.2f} INR" for k,v in results.items()),flush=True)
    return {"version":VERSION,"provenance":"held_out_synthetic_commercial_replay_not_TBO",
            "commercial_validated":False,"execution_authorized":False,"model_sha256":mhash,
            "history_sha256":manifest["sha256"],"history_binding":manifest["replay_binding"],"policy_sha256":policy_hash,
            "training_freeze":FREEZE.isoformat(),"service_start":days[indices[0]].isoformat(),
            "service_end":days[indices[-1]].isoformat(),"cohorts_per_horizon":len(indices),
            "service_stride_days":STRIDE,
            "products_per_cohort":len(products),"initial_budget_paise_per_strategy_horizon":budget,
            "risk_profile":PROFILE,"replay_solver_seconds":p["solver_time_seconds"],
            "horizons":output,"decisions":audit_rows,
            "limitations":["Separate independent horizon experiments; never sum their outcomes.",
                "H1 synthetic outcomes, full-cycle cancellation proxy, dedicated prebuy demand channel; no true incremental bookings or market-wide fill.",
                "Historical observations and synthetic event flags only; original simulator neutral seasonality index because source archive compiled later.",
                "H4 archived mock quote instead of on-demand generated quote, one cheaper minimum-feasible supplier; one decision per service cohort, no revisit of deferred lots.",
                "Markdown capped at final synthetic price; no realized price uplift or causal demand response; zero salvage; cash settles service+1.",
                "Fixed-trade 20% demand / 15% price stress; no adaptive decisions under stress. No test-set tuning or real commercial validation.",
                "Sparse fortnightly service-date sampling; same lead per horizon rather than exact dashboard search windows; H5 incumbent may be time limited."]}
