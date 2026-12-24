"""H2 model artifacts, forecasting, audit and safe failure."""
from datetime import date,datetime,timedelta,timezone
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from procure_iq.manager import advanced_forecast as h2
from procure_iq.manager.buying import BuyingEngine,audit,candidates,load_policy,make_options,optimize
from procure_iq.manager.calendar import CalendarReview
from procure_iq.manager.hotels import load_hotels
from procure_iq.manager.ledger import Ledger,LedgerError
from procure_iq.manager.market import signal_context
from procure_iq.manager.performance import learning_snapshot

ROOT=Path(__file__).resolve().parents[2]
DATA=ROOT/"datasets/india_market_calendar/v1"
MODEL=ROOT/"datasets/manager_forecast/v2"
POLICY=ROOT/"configs/manager_buying.json"
TODAY=date(2026,12,23)


class AdvancedForecastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy,_=load_policy(POLICY)
        cls.market,cls.ci,cls.ri=signal_context(DATA,TODAY,"yearly")
        cls.hotel_hash,cls.hotels=load_hotels(ROOT/"datasets/hotel_catalog/v1")
        cls.model_hash,cls.artifact=h2.load_advanced(MODEL,cls.market["dataset_hash"],cls.hotel_hash,TODAY)

    def test_artifact_metrics_manifest(self):
        m=json.loads((MODEL/"manifest.json").read_text())
        for name,key in [("model.json","model_sha256"),("metrics.json","metrics_sha256")]:
            self.assertEqual(sha256((MODEL/name).read_bytes()).hexdigest(),m[key])
        self.assertEqual(len(self.artifact["profiles"]),79)
        stats=json.loads((MODEL/"metrics.json").read_text())
        self.assertFalse(stats["commercial_forecast_validated"])
        self.assertEqual(stats["test"]["rows"],59408)
        self.assertLess(stats["test"]["remaining_requests"]["p50_mae"],stats["test"]["remaining_requests"]["rolling_mature_mean_mae"])
        self.assertEqual(len(stats["test"]["by_type_and_lead"]),12)

    def test_fail_closed(self):
        for market,hotel,when in [("wrong",self.hotel_hash,TODAY),(self.market["dataset_hash"],"wrong",TODAY),
                                  (self.market["dataset_hash"],self.hotel_hash,date(2026,10,1))]:
            with self.assertRaises(LedgerError):h2.load_advanced(MODEL,market,hotel,when)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"model";shutil.copytree(MODEL,root)
            (root/"model.json").write_text("{}")
            with self.assertRaises(LedgerError):h2.load_advanced(root,self.market["dataset_hash"],self.hotel_hash,TODAY)

    def test_leads_and_portfolio(self):
        self.assertEqual([h2.lead_bucket(x) for x in (0,1,6,7,29,30,89,90,179,180,364,365)],[0,1,1,7,7,30,30,90,90,180,180,365])
        for horizon in ("weekly","monthly","quarterly","yearly"):
            events=CalendarReview(DATA).review(TODAY,horizon,"Goa")["events"]
            args=(TODAY,horizon,0,"Goa",self.policy,self.ci,self.ri,set())
            offers=candidates(*args,hotels=self.hotels,events=events,forecast=self.artifact)
            self.assertTrue(offers)
            for c in offers:
                f=c["history_forecast"]
                self.assertLessEqual(f["lead_bucket_days"],c["lead_days"])
                self.assertGreater(c["lead_days"],0)
                self.assertGreaterEqual(f["history_age_days"],0)
                self.assertFalse(f["live_booking_snapshot_used"])
                self.assertFalse(f["commercial_forecast_validated"])
                self.assertEqual(f["history_observation_count"],28)
                self.assertEqual(sorted(c["demand"]),c["demand"])
                self.assertEqual(sorted(c["net_prices"]),c["net_prices"])
                self.assertEqual(sorted(f["remaining_requests"]),f["remaining_requests"])
                self.assertTrue(0<=f["future_sold_out_probability"]<=1)
                self.assertEqual(c["unit_cost_paise"],f["indicative_quote_paise"][1])
                self.assertEqual(len(c["demand"]),20)
            opts=make_options(offers,10000000,self.policy)
            chosen,metrics,_=optimize(opts,10000000,"balanced",self.policy)
            self.assertEqual(metrics,audit(chosen,10000000,"balanced",self.policy))
            self.assertGreaterEqual(metrics["remaining_budget_paise"],0)

    def test_manual_approval_rebuilds_forecast(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger=Ledger(Path(tmp)/"db.sqlite3",lambda:datetime(2026,12,23,8,tzinfo=timezone.utc))
            engine=BuyingEngine(ledger,CalendarReview(DATA),POLICY)
            ledger.execute("initialize",{"budget":"100000"},"planner","h2-initial-budget-001")
            args=("100000","quarterly",0,"all","balanced","planner")
            p=engine.generate(*args,"h2-generate-0001",forecast_mode="advanced")
            self.assertEqual(p["model_version"],h2.VERSION)
            self.assertEqual(p["forecast_model_hash"],self.model_hash)
            self.assertTrue(p["positions"])
            self.assertEqual(engine.generate(*args,"h2-generate-0001",forecast_mode="advanced"),p)
            with self.assertRaises(LedgerError):engine.generate(*args,"h2-generate-0001",forecast_mode="simulation")
            self.assertEqual(ledger.summary()["available_cash_paise"],10000000)
            self.assertTrue(all("History-based ML" in c["explanation"][2]["text"] for c in p["positions"]))
            with patch.object(engine,"get_forecast",return_value=("wrong",self.artifact)):
                with self.assertRaisesRegex(LedgerError,"Forecast model changed"):
                    engine.approve(p["plan_id"],"planner","h2-approval-001")
            receipt=engine.approve(p["plan_id"],"planner","h2-approval-001")
            self.assertFalse(receipt["execution_authorized"])
            self.assertEqual(ledger.summary()["available_cash_paise"],10000000-p["metrics"]["capital_paise"])
            self.assertTrue(engine.approve(p["plan_id"],"planner","h2-approval-001")["replayed"])

    def test_feedback_mode_separation(self):
        versions=["manager-named-hotels-v4","manager-quantile-v1",h2.VERSION]
        rows=[{"forecast":{"model_version":v}} for v in versions]
        with patch("procure_iq.manager.performance.read_outcomes",return_value=(rows,{})), \
             patch("procure_iq.manager.performance.training_rows",return_value=rows), \
             patch("procure_iq.manager.performance.snapshot_hash",return_value="hash"), \
             patch("procure_iq.manager.performance.cohort_learning",return_value={}) as cohort:
            for i,mode in enumerate(("simulation","ml","advanced")):
                learning_snapshot(None,None,TODAY,1,"now",mode);cohort.assert_called_once_with([rows[i]]);cohort.reset_mock()

    @unittest.skipUnless(importlib.util.find_spec("sklearn"),"Optional forecast-training dependencies")
    def test_training_features_exclude_target_checkpoint_and_future(self):
        spec=importlib.util.spec_from_file_location("train_h2",ROOT/"scripts/train_advanced_forecast.py")
        train=importlib.util.module_from_spec(spec);spec.loader.exec_module(train)
        days=[date(2024,1,1)+timedelta(days=i) for i in range(45)]
        products=[{"product_type":"hotel"}]
        a=np.ones((45,1,len(train.LEADS),len(h2.HISTORY_FIELDS)),np.float32)
        f=np.zeros((45,1,len(train.LEADS),3),np.float32)
        y=np.zeros((45,1,len(train.LEADS),5),np.float32)
        before=train.prepare(products,days,a,f,y,stride=1)
        a[28:]=500;y[28:]=200
        after=train.prepare(products,days,a,f,y,stride=1)
        # First six rows at d=28 can use neither target-day snapshots nor
        # any future data; changing labels may change targets, never features.
        np.testing.assert_array_equal(before[0][:6],after[0][:6])
        self.assertFalse(np.array_equal(before[1][:6],after[1][:6]))
        self.assertTrue(np.all(before[0][:6,-len(h2.HISTORY_FIELDS):]==1))
        self.assertTrue(np.all(before[3]>before[2]))
