import copy
from datetime import date, datetime, timezone
from pathlib import Path
import shutil
import tempfile
import unittest

from procure_iq.manager.buying import BuyingEngine, audit, candidates, load_policy, make_options, optimize
from procure_iq.manager.calendar import CalendarReview, range_end
from procure_iq.manager.ledger import Ledger, LedgerError
from procure_iq.manager.market import load_market, signal_context

ROOT=Path(__file__).resolve().parents[2]
DATA=ROOT/"datasets/india_market_calendar/v1"
POLICY=ROOT/"configs/manager_buying.json"
TODAY=date(2026,12,20)


class BuyingModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p,_=load_policy(POLICY)
        cls.c,cls.ci,cls.ri=signal_context(DATA,TODAY,"monthly")

    def test_real_proxy_evaluation(self):
        v=self.c["validation"]
        self.assertEqual(v["airport_arrivals"]["test_rows"],160)
        self.assertEqual(v["directed_route_passengers"]["test_rows"],1980)
        for score in v.values():self.assertLess(score["seasonal_wape_pct"],score["flat_wape_pct"])
        self.assertEqual(len(self.c["markers"]),15)
        self.assertFalse(self.c["commercial_forecast_validated"])
        self.assertTrue(all(r["origin"]!=r["destination"] and r["elevated"]==(r["peak_index"]>=110) for r in self.c["routes"]))

    def test_no_future_knowledge_or_tamper(self):
        with self.assertRaises(LedgerError):load_market(DATA,date(2026,12,19))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"data";shutil.copytree(DATA,root)
            with (root/"route_monthly_observations.csv").open("a") as h:h.write("tampered")
            with self.assertRaises(LedgerError):load_market(root,TODAY)

    def test_horizons_and_separate_lead(self):
        counts=[]
        for horizon in ("weekly","monthly","quarterly","yearly"):
            offers=candidates(TODAY,horizon,0,"all",self.p,self.ci,self.ri,set())
            counts.append(len(offers))
            self.assertTrue(all(TODAY<=date.fromisoformat(c["service_date"])<range_end(TODAY,horizon) for c in offers))
            self.assertTrue(all(c["unit_cost_paise"]%100==0 for c in offers))
        self.assertEqual(counts,sorted(set(counts)))
        self.assertFalse(candidates(TODAY,"weekly",7,"all",self.p,self.ci,self.ri,set()))
        offers=candidates(TODAY,"yearly",180,"Goa",self.p,self.ci,self.ri,set())
        self.assertTrue(offers and all(o["city"]=="Goa" and o["lead_days"]>=180 for o in offers))
        existing={offers[0]["key"]}
        self.assertNotIn(offers[0]["key"],{o["key"] for o in candidates(TODAY,"yearly",180,"Goa",self.p,self.ci,self.ri,existing)})

    def test_deterministic_offers_and_exact_risk(self):
        c=candidates(TODAY,"monthly",0,"all",self.p,self.ci,self.ri,set())
        self.assertEqual(c,candidates(TODAY,"monthly",0,"all",self.p,self.ci,self.ri,set()))
        budget=10_000_000
        options=make_options(c,budget,self.p)
        selected,m,status=optimize(options,budget,"balanced",self.p)
        self.assertTrue(selected)
        self.assertEqual(m,audit(selected,budget,"balanced",self.p))
        self.assertLessEqual(m["capital_paise"],budget)
        self.assertLessEqual(m["cvar_paise"],m["risk_limit_paise"])
        losses=sorted([max(0,-x) for x in m["scenario_profits_paise"]],reverse=True)
        self.assertEqual(m["cvar_paise"],(sum(losses[:2])+1)//2)
        with self.assertRaises(ValueError):audit(selected+[selected[0]],budget,"balanced",self.p)
        corrupt=copy.deepcopy(selected);corrupt[0]["scenario_profits_paise"][0]+=1
        with self.assertRaises(ValueError):audit(corrupt,budget,"balanced",self.p)

    def test_no_positive_plan_and_tiny_budget(self):
        c=candidates(TODAY,"weekly",0,"all",self.p,self.ci,self.ri,set())
        self.assertEqual(make_options(c,10000,self.p),[])
        chosen,m,status=optimize([],10000,"conservative",self.p)
        self.assertEqual(chosen,[]);self.assertEqual(m["capital_paise"],0)
        self.assertEqual(m["risk_limit_paise"],500)


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.clock=datetime(2026,12,20,8,tzinfo=timezone.utc)
        self.ledger=Ledger(Path(self.temp.name)/"ledger.sqlite3",lambda:self.clock)
        self.engine=BuyingEngine(self.ledger,CalendarReview(DATA),POLICY)
        self.ledger.execute("initialize",{"budget":"100000"},"planner","init-budget-000001")

    def plan(self,request_id="generate-plan-0001"):
        return self.engine.generate("100000","monthly",0,"all","balanced","planner",request_id)

    def test_confirm_batch_retry_and_persistence(self):
        p=self.plan()
        self.assertEqual(self.plan(),p)
        self.assertEqual(self.ledger.summary()["available_cash_paise"],10_000_000)
        r=self.engine.approve(p["plan_id"],"planner","approve-plan-00001")
        self.assertEqual(len(r["lot_ids"]),len(p["positions"]))
        self.assertEqual(r["available_cash_paise"],10_000_000-p["metrics"]["capital_paise"])
        self.assertFalse(r["execution_authorized"])
        replay=self.engine.approve(p["plan_id"],"planner","approve-plan-00002")
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["lot_ids"],r["lot_ids"])
        self.assertEqual(self.ledger.verify_journal()["lots"],len(r["lot_ids"]))
        other=BuyingEngine(Ledger(self.ledger.path,lambda:self.clock),CalendarReview(DATA),POLICY)
        self.assertEqual(other.get(p["plan_id"])["approval"]["lot_ids"],r["lot_ids"])
        self.assertTrue(other.list()["records"][0]["approved"])
        self.assertEqual(self.ledger.summary()["realized_net_paise"],0)

    def test_stale_ledger_and_cross_date(self):
        p=self.plan()
        self.ledger.execute("purchase",{"reference":"Manual","product_type":"hotel","city":"Goa","origin":None,
            "supplier":"Demo","product":"Room","service_date":"2026-12-31","units":1,"unit_cost":"100","ask":"200"},
            "planner","manual-buy-000001")
        with self.assertRaisesRegex(LedgerError,"stale"):self.engine.approve(p["plan_id"],"planner","approve-plan-00001")
        p=self.engine.generate("99900","monthly",0,"all","balanced","planner","fresh-plan-000001")
        self.clock=datetime(2026,12,21,8,tzinfo=timezone.utc)
        with self.assertRaisesRegex(LedgerError,"stale"):self.engine.approve(p["plan_id"],"planner","approve-plan-00002")

    def test_batch_failure_rolls_back(self):
        p=self.plan();self.assertGreater(len(p["positions"]),1)
        with self.ledger.transaction(write=True) as db:
            db.execute("""CREATE TRIGGER abort_second BEFORE INSERT ON lots
                          WHEN NEW.reference LIKE '%-02' BEGIN SELECT RAISE(ABORT,'test'); END""")
        with self.assertRaises(Exception):self.engine.approve(p["plan_id"],"planner","approve-plan-00001")
        self.assertEqual(self.ledger.summary()["available_cash_paise"],10_000_000)
        self.assertEqual(self.ledger.verify_journal()["lots"],0)
        self.assertIsNone(self.engine.get(p["plan_id"])["approval"])

    def test_role_and_overspend(self):
        with self.assertRaises(LedgerError):self.engine.generate("100001","monthly",0,"all","balanced","planner","overbudget-00001")
        with self.assertRaises(LedgerError):self.engine.generate("100000","monthly",0,"all","balanced","viewer","viewer-plan-0001")
        p=self.plan()
        with self.assertRaises(LedgerError):self.engine.approve(p["plan_id"],"viewer","viewer-approve-01")
