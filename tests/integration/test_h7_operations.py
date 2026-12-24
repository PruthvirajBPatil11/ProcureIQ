"""Manager operational acceptance on isolated state; no provider/API calls."""
from datetime import datetime, timezone
from pathlib import Path
import json
import shutil
import sqlite3
from contextlib import closing
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from procure_iq.api.main import create_app
from procure_iq.manager.backups import snapshot_ledger,inspect_backup
from procure_iq.manager.ledger import Ledger
from procure_iq.cli import import_ledger

ROOT=Path(__file__).resolve().parents[2]
NOW=datetime(2026,12,23,8,tzinfo=timezone.utc)

class H7OperationsTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        shutil.copytree(ROOT/"datasets",self.root/"datasets",ignore=shutil.ignore_patterns("commercial_history"))
        shutil.copytree(ROOT/"configs",self.root/"configs")
    def start(self):
        app=create_app(self.root,test_mode=True,auth_mode="required")
        app.state.manager_ledger.clock=lambda:NOW
        keys=json.loads((self.root/"data/manager/access/credentials.json").read_text())
        return app,TestClient(app),("planner",keys["planner"]),("viewer",keys["viewer"])
    def test_core_readiness_models_reference_and_metrics(self):
        app,c,planner,viewer=self.start()
        self.assertEqual(c.get("/ready").json(),{"status":"ready","execution_authorized":False})
        for path in ("/metrics","/api/v2/operations","/api/v2/validation"):
            self.assertEqual(c.get(path).status_code,401)
        self.assertEqual(c.get("/metrics",auth=viewer).status_code,403)
        response=c.get("/metrics",auth=planner)
        self.assertEqual(response.status_code,200)
        self.assertIn("procureiq_http_requests_total",response.text)
        self.assertNotIn(planner[1],response.text)
        checks=c.get("/api/v2/operations",auth=planner).json()
        self.assertEqual(set(checks["core"].values()),{"verified"})
        self.assertEqual(set(checks["forecast_engines"].values()),{"available"})
        self.assertFalse(checks["execution_authorized"])
        self.assertEqual(checks["events"]["fresh_scopes"],0)
        evidence=c.get("/api/v2/validation",auth=viewer).json()
        self.assertFalse(evidence["commercial_validated"])
        self.assertEqual(evidence["cohorts"],9)
        original=json.loads((ROOT/"docs/evidence/h6_replay.json").read_text())
        for h,modes in evidence["horizons"].items():
            for mode,v in modes.items():
                self.assertEqual(v["contribution_paise"],original["horizons"][h]["strategies"][mode]["contribution_paise"])
        (self.root/"datasets/manager_forecast/v2/model.json").write_text("{}")
        self.assertEqual(c.get("/ready").status_code,200)  # optional engine fails closed, original simulator works
        self.assertEqual(c.get("/api/v2/operations",auth=planner).json()["forecast_engines"]["advanced"],"unavailable")
        (self.root/"datasets/validation/v1/reference.json").write_text("{}")
        self.assertEqual(c.get("/api/v2/validation",auth=viewer).status_code,503)
        (self.root/"configs/manager_buying.json").write_text("{}")
        self.assertEqual(c.get("/ready").status_code,503)
    @patch.dict('os.environ', {'PROCURE_IQ_PLAN_LIMIT': '0'})
    def test_all_four_horizons_and_three_engines_with_mock_quotes(self):
        app,c,planner,_=self.start()
        r=c.post("/api/v2/budget",json={"budget":"1000000","request_id":"h7-matrix-init-001"},auth=planner)
        self.assertEqual(r.status_code,201,r.text)
        count=0;selected=0
        for mode in ("simulation","ml","advanced"):
            # All twelve plans use the same authenticated API instance.
            auth=planner
            for horizon in ("weekly","monthly","quarterly","yearly"):
                payload={"budget":"100000","horizon":horizon,"city":"Goa","profile":"balanced",
                         "forecast_mode":mode,"supplier_strategy":True,"request_id":f"h7-matrix-{mode}-{horizon}"}
                res=c.post("/api/v2/buying/plans",json=payload,auth=planner)
                self.assertEqual(res.status_code,201,(mode,horizon,res.text))
                plan=res.json();count+=1
                self.assertFalse(plan["execution_authorized"])
                self.assertEqual(plan["inputs"].get("forecast_mode","simulation"),mode)
                self.assertEqual(plan["inputs"]["horizon"],horizon)
                self.assertLessEqual(plan["metrics"]["capital_paise"],10_000_000)
                for p in plan["positions"]:
                    selected+=1
                    self.assertIn("supplier_quote",p);self.assertIn("purchase_strategy",p)
                self.assertEqual(c.get("/api/v2/summary",auth=planner).json()["available_cash_paise"],100_000_000)
        self.assertEqual(count,12);self.assertGreater(selected,0)
        print(json.dumps({"h7_buying_matrix":{"plans":count,"selected_positions":selected,"approval_not_executed":True}}))
    def test_backup_restore_drill_and_no_overwrite(self):
        app,c,planner,_=self.start()
        self.assertEqual(c.post("/api/v2/budget",json={"budget":"100000","request_id":"h7-backup-init-001"},auth=planner).status_code,201)
        p=c.post("/api/v2/buying/plans",json={"budget":"100000","horizon":"monthly","city":"all","profile":"balanced",
                 "request_id":"h7-backup-plan-001"},auth=planner)
        self.assertEqual(p.status_code,201,p.text);plan=p.json();self.assertTrue(plan["positions"])
        a=c.post("/api/v2/buying/plans/"+plan["plan_id"]+"/approve",json={"confirmed":True,"request_id":"h7-backup-confirm-001"},auth=planner)
        self.assertEqual(a.status_code,201,a.text)
        ledger=app.state.manager_ledger
        expected=ledger.verify_journal()
        dest=self.root/"snapshot.sqlite3"
        # Source WAL is open; snapshot must include committed latest purchases.
        with ledger.transaction():
            backup=snapshot_ledger(ledger.path,dest)
        self.assertEqual(backup["status"],"backup_verified")
        self.assertEqual(inspect_backup(dest),expected)
        with self.assertRaisesRegex(ValueError,"exists"):snapshot_ledger(ledger.path,dest)
        restored=self.root/"restore"/"ledger.sqlite3"
        self.assertEqual(import_ledger(dest,restored),expected)
        self.assertEqual(Ledger(restored).verify_journal(),expected)
        _,other,auth,_=self.start()
        self.assertEqual(auth,planner)
        self.assertEqual(other.get("/api/v2/verify",auth=auth).json(),expected)
        with closing(sqlite3.connect(dest)) as db:
            db.execute("DROP TRIGGER journal_no_update");db.commit()
        with self.assertRaisesRegex(ValueError,"triggers"):inspect_backup(dest)

if __name__=="__main__":unittest.main()
