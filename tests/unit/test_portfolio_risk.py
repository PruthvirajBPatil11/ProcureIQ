from datetime import date,datetime,timezone,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from procure_iq.manager import portfolio as h5
from procure_iq.manager.buying import audit,load_policy,BuyingEngine
from procure_iq.manager.calendar import CalendarReview
from procure_iq.manager.ledger import Ledger

ROOT=Path(__file__).resolve().parents[2]
P,_=load_policy(ROOT/"configs/manager_buying.json")
TODAY=date(2026,12,23)
NOW=datetime(2026,12,23,8,tzinfo=timezone.utc)

def snapshot(cost=0,base=None,stress=None,exposure=()):
    return {"snapshot_hash":"test","as_of_ist":TODAY.isoformat(),"cash_paise":100_000,"outstanding_paise":cost,
        "open_lot_count":int(bool(cost)),"valuation_counts":{},"largest_stressed_holdings":[],
        "base":base or [0]*20,"stress":stress or [0]*20,"exposure":list(exposure)}

def option(key,city="goa",supplier="Supplier A",cost=1000,demand=None,net=None):
    d=demand or [0,0]+[5]*18
    prices=net or [2400]*20
    capital=5*cost
    return {"key":key,"choice_group":key,"city":city,"supplier":supplier,"product_type":"hotel",
      "service_date":"2027-01-15","units":5,"unit_cost_paise":cost,"capital_paise":capital,
      "demand":d,"net_prices":prices,"scenario_profits_paise":[min(5,x)*v-capital for x,v in zip(d,prices)]}

class PortfolioTests(unittest.TestCase):
    def test_correlated_fixed_loss_blocks_otherwise_eligible_lot(self):
        budget=100_000;s=snapshot(10_000,[-8000]*2+[0]*18,[-8000]*2+[0]*18)
        expensive=option("expensive"); cheap=option("cheap",city="delhi",cost=500)
        self.assertGreater(audit([expensive],budget,"balanced",P)["objective_paise"],0)
        with self.assertRaises(ValueError):h5.report(s,[expensive],budget,"balanced",P)
        chosen,m,status=h5.solve([expensive,cheap],s,budget,"balanced",P,audit)
        self.assertEqual([o["key"] for o in chosen],["cheap"])
        r=h5.report(s,chosen,budget,"balanced",P)
        self.assertEqual(r["before"]["cvar_paise"],8000)
        self.assertEqual(r["after_no_event"]["cvar_paise"],10500)
        self.assertEqual(r["combined_cvar_limit_paise"],11000)
        self.assertEqual(r["cash_after_paise"],97500)

    def test_concentration_existing_supplier_case_normalized(self):
        budget=100_000
        s=snapshot(30_000,exposure=[{"group":"supplier_cap_pct","name":"supplier a","capital_paise":30_000}])
        denied=option("denied",supplier="  SUPPLIER   A ")
        allowed=option("allowed",supplier="Supplier B",city="mumbai")
        chosen,_,_=h5.solve([denied,allowed],s,budget,"balanced",P,audit)
        self.assertEqual([o["key"] for o in chosen],["allowed"])
        with self.assertRaises(ValueError):h5.report(s,[denied],budget,"balanced",P)

    def test_severe_stress_gate_independent_of_normal_cvar(self):
        budget=100_000;s=snapshot(20_000,[-1000]*2+[0]*18,[-18000]*2+[0]*18)
        o=option("stress",cost=1400,demand=[1,1]+[10]*18,net=[3500]*20)
        # Normal scenario passes, while joint severe stress would exceed 24k.
        r=h5.report(s,[o],budget,"balanced",P,strict=False)
        self.assertLessEqual(r["after_no_event"]["cvar_paise"],r["combined_cvar_limit_paise"])
        self.assertIn("combined_stress_limit",r["violations"])
        chosen,_,_=h5.solve([o],s,budget,"balanced",P,audit)
        self.assertFalse(chosen)

    def test_existing_breach_keeps_no_buy_and_no_offset(self):
        s=snapshot(20_000,[-20_000]*20,[-20_000]*20)
        chosen,_,status=h5.solve([option("high_profit",demand=[5]*20)],s,100_000,"balanced",P,audit)
        self.assertFalse(chosen);self.assertEqual(status,"existing_portfolio_limit_breach")
        r=h5.report(s,[],100_000,"balanced",P)
        self.assertFalse(r["eligible"]);self.assertIn("existing_cvar_limit",r["preexisting_breaches"])
        self.assertEqual(r["new_capital_paise"],0)

    def test_no_event_upside_does_not_waive_risk(self):
        s=snapshot(10_000,[-8000]*2+[0]*18,[-8000]*2+[0]*18)
        optimistic=option("uplift",demand=[5]*20)
        optimistic["event_sensitivity"]={"no_event_demand":[0,0]+[5]*18}
        self.assertLess(h5.tail_loss(optimistic["scenario_profits_paise"]),1000)
        chosen,_,_=h5.solve([optimistic],s,100_000,"balanced",P,audit)
        self.assertFalse(chosen)

    def test_approved_remaining_demand_markdown_and_time_decay(self):
        row={"units":10,"sold":2,"expired":0,"unit_cost":1000,"ask":1500,"service_date":"2027-01-12"}
        pos={"ask_paise":2000,"demand":[15]*20,"net_prices":[1800]*20,
             "event_sensitivity":{"no_event_demand":[10]*20}}
        why,base,stress=h5.holding_scenarios(row,pos,TODAY,date(2027,1,2),3)
        # (10 - 2 sold) * (10/20 remaining days) = 4 units, and 1800 * .75 = 1350.
        self.assertEqual(why,"approved_forecast_runoff")
        self.assertEqual(base,[4*1350-8000]*20)
        self.assertEqual(stress,[3*(1350*85//100)-8000]*20)
        row["ask"]=4000
        _,high,_=h5.holding_scenarios(row,pos,TODAY,date(2027,1,2),3)
        self.assertEqual(high,[2*1800-8000]*20)
        self.assertEqual(h5.holding_scenarios(row,pos,TODAY,date(2027,1,12),3)[1],[-8000]*20)
        self.assertEqual(h5.holding_scenarios(row,None,None,TODAY,3)[1],[-8000]*20)
        self.assertEqual(h5.holding_scenarios(row,pos,TODAY,TODAY,3,True)[0],"shared_demand_overlap")

    def test_capture_reconciles_partial_sale_due_inventory_and_expiry(self):
        with TemporaryDirectory() as tmp:
            clock=[NOW];l=Ledger(Path(tmp)/"ledger.sqlite3",lambda:clock[0])
            l.execute("initialize",{"budget":"10000"},"planner","h5-budget-000001")
            receipt=l.execute("purchase",{"reference":"M-1","product_type":"hotel","city":"Goa","origin":None,"supplier":"Manual",
                "product":"Manual room","service_date":"2026-12-24","units":10,"unit_cost":"100","ask":"200"},"planner","h5-purchase-0001")
            l.execute("settle_sale",{"lot_id":receipt["lot_id"],"version":1,"units":3,"unit_revenue":"200","fees":"0","reason":"fixture"},"planner","h5-settlement-0001")
            with l.transaction() as db:s=h5.capture(l,db,TODAY,P)
            self.assertEqual(s["outstanding_paise"],70000)
            self.assertEqual(s["base"],[-70000]*20)
            self.assertEqual(s["valuation_counts"],{"no_verified_forecast":1})
            clock[0]+=timedelta(days=2)
            with l.transaction() as db:past=h5.capture(l,db,l._today(),P)
            self.assertEqual(past["valuation_counts"],{"service_due_or_past":1})
            l.execute("expire",{"lot_id":receipt["lot_id"],"version":2,"reason":"fixture expiry"},"planner","h5-expiry-000001")
            with l.transaction() as db:after=h5.capture(l,db,l._today(),P)
            self.assertEqual(after["outstanding_paise"],0)
            self.assertEqual(after["base"],[0]*20)
            self.assertEqual(l.verify_journal()["status"],"verified")
