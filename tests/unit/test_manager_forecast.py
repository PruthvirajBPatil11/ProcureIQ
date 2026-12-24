import copy
from datetime import date, datetime, timezone
from hashlib import sha256
import gzip
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from procure_iq.manager.buying import BuyingEngine, audit, candidates, load_policy
from procure_iq.manager.calendar import CalendarReview
from procure_iq.manager.forecast import (FEATURES, TARGETS, VERSION, features,
                                        load_forecast, quantiles)
from procure_iq.manager.ledger import Ledger, LedgerError
from procure_iq.manager.market import signal_context

ROOT=Path(__file__).resolve().parents[2]
DATA=ROOT/"datasets/india_market_calendar/v1"
MODEL=ROOT/"datasets/manager_forecast/v1"
POLICY=ROOT/"configs/manager_buying.json"
TODAY=date(2026,12,23)


class ForecastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p,_=load_policy(POLICY)
        cls.ctx,cls.ci,cls.ri=signal_context(DATA,TODAY,"yearly")
        cls.hash,cls.forecast=load_forecast(MODEL,cls.ctx["dataset_hash"])
        cls.events=CalendarReview(DATA).review(TODAY,"yearly")["events"]

    def test_artifact_and_dataset_integrity(self):
        manifest=json.loads((MODEL/"manifest.json").read_text())
        for name,key in (("synthetic_bookings.csv.gz","dataset_sha256"),("metrics.json","metrics_sha256"),("model.json","model_sha256")):
            self.assertEqual(sha256((MODEL/name).read_bytes()).hexdigest(),manifest[key])
        with gzip.open(MODEL/"synthetic_bookings.csv.gz","rt") as f:
            self.assertIn("label_provenance",f.readline())
            self.assertTrue(f.readline().rstrip().endswith(",synthetic"))
        metrics=json.loads((MODEL/"metrics.json").read_text())
        self.assertFalse(metrics["commercial_forecast_validated"])
        self.assertGreater(metrics["row_counts"]["test"],1000)
        self.assertLess(metrics["metrics"]["test"]["gross_units"]["mae_p50"],metrics["metrics"]["test"]["gross_units"]["constant_train_median_mae"])

    def test_forecast_and_all_horizons(self):
        for horizon in ("weekly","monthly","quarterly","yearly"):
            events=CalendarReview(DATA).review(TODAY,horizon,"Goa")["events"]
            args=(TODAY,horizon,0,"Goa",self.p,self.ci,self.ri,set())
            simulated=candidates(*args,events=events)
            ml=candidates(*args,events=events,forecast=self.forecast)
            self.assertEqual([c["key"] for c in simulated],[c["key"] for c in ml])
            self.assertEqual(ml,candidates(*args,events=events,forecast=self.forecast))
            self.assertTrue(ml)
            for s,m in zip(simulated,ml,strict=True):
                self.assertEqual(s["unit_cost_paise"],m["unit_cost_paise"])
                self.assertNotIn("ml_forecast",s)
                self.assertEqual(len(m["demand"]),20)
                self.assertLessEqual(m["demand"][0],m["ml_forecast"]["gross_demand_units"][1]*self.p["scenario_demand_factors_pct"][0]/100)
                self.assertIn("2 adverse",m["ml_forecast"]["scenario_construction"])
                self.assertEqual(m["demand"],sorted(m["demand"]))
                self.assertTrue(all(0<=x<=200 for x in m["demand"]))
                self.assertEqual(m["net_prices"],sorted(m["net_prices"]))
                self.assertEqual(m["ml_forecast"]["gross_demand_units"],sorted(m["ml_forecast"]["gross_demand_units"]))
            self.assertTrue(any(s["demand"]!=m["demand"] for s,m in zip(simulated,ml,strict=True)))

    def test_event_calendar_flags_and_model_response(self):
        day=date(2027,1,1)
        event={"markets":["Goa"],"start_date":day.isoformat(),"end_date":day.isoformat(),
               "scope":"local","precision":"day","date_status":"published_schedule"}
        a=features("hotel",None,"Goa",day,10,105,[])
        b=features("hotel",None,"Goa",day,10,105,[event])
        self.assertEqual(len(a),len(FEATURES))
        self.assertEqual((a[8],b[8]),(0,1))
        qa,qb=quantiles(self.forecast["models"],a),quantiles(self.forecast["models"],b)
        self.assertGreater(qb["gross_units"][1],qa["gross_units"][1])
        for target in TARGETS:self.assertEqual(qb[target],sorted(qb[target]))

    def test_tamper_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"model";shutil.copytree(MODEL,root)
            with self.assertRaises(LedgerError):load_forecast(root,"not-current-market")
            (root/"model.json").write_text("{}")
            with self.assertRaises(LedgerError):load_forecast(root,self.ctx["dataset_hash"])

    def test_ml_approval_and_simulation_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger=Ledger(Path(tmp)/"ledger.sqlite3",lambda:datetime(2026,12,23,8,tzinfo=timezone.utc))
            engine=BuyingEngine(ledger,CalendarReview(DATA),POLICY)
            ledger.execute("initialize",{"budget":"100000"},"planner","initial-budget-0001")
            args=("100000","monthly",0,"all","balanced","planner")
            old=engine.generate(*args,"simulation-plan-001")
            self.assertNotIn("forecast_model_hash",old)
            p=engine.generate(*args,"ml-forecast-plan-01",forecast_mode="ml")
            self.assertEqual(p["model_version"],VERSION)
            self.assertEqual(p["forecast_model_hash"],self.hash)
            self.assertTrue(p["positions"])
            self.assertFalse(p["commercial_forecast_validated"])
            self.assertTrue(all("ml_forecast" in c for c in p["positions"]))
            self.assertEqual(p["metrics"],audit(p["positions"],10000000,"balanced",self.p))
            self.assertEqual(ledger.summary()["available_cash_paise"],10000000)
            with patch.object(engine,"forecast",return_value=("changed-hash",self.forecast)):
                with self.assertRaisesRegex(LedgerError,"Forecast model changed"):
                    engine.approve(p["plan_id"],"planner","ml-forecast-approval")
            receipt=engine.approve(p["plan_id"],"planner","ml-forecast-approval")
            self.assertFalse(receipt["execution_authorized"])
            self.assertEqual(ledger.summary()["available_cash_paise"],10000000-p["metrics"]["capital_paise"])

    def test_feedback_does_not_mix_engines(self):
        from procure_iq.manager.performance import learning_snapshot
        sim={"forecast":{"model_version":"manager-named-hotels-v4"}}
        ml={"forecast":{"model_version":VERSION}}
        with patch("procure_iq.manager.performance.read_outcomes",return_value=([sim,ml],{})), \
             patch("procure_iq.manager.performance.training_rows",return_value=[sim,ml]), \
             patch("procure_iq.manager.performance.snapshot_hash",return_value="hash"), \
             patch("procure_iq.manager.performance.cohort_learning",return_value={}) as cohorts:
            learning_snapshot(None,None,TODAY,1,"now","ml")
            cohorts.assert_called_once_with([ml])
            cohorts.reset_mock()
            learning_snapshot(None,None,TODAY,1,"now","simulation")
            cohorts.assert_called_once_with([sim])

    def test_missing_model_does_not_break_simulator(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"datasets"
            shutil.copytree(DATA,root/"india_market_calendar/v1")
            shutil.copytree(ROOT/"datasets/hotel_catalog",root/"hotel_catalog")
            ledger=Ledger(Path(tmp)/"db.sqlite3",lambda:datetime(2026,12,23,8,tzinfo=timezone.utc))
            engine=BuyingEngine(ledger,CalendarReview(root/"india_market_calendar/v1"),POLICY)
            ledger.execute("initialize",{"budget":"100000"},"planner","initial-budget-0001")
            args=("100000","weekly",0,"Goa","balanced","planner")
            with self.assertRaisesRegex(LedgerError,"select Simulation"):
                engine.generate(*args,"ml-missing-plan-001",forecast_mode="ml")
            self.assertNotIn("forecast_model_hash",engine.generate(*args,"sim-still-works-001"))
