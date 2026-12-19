import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from procure_iq.core.config import load_config
from procure_iq.data.simulator.settings import SimulatorSettings, load_simulator_settings
from procure_iq.data.simulator.storage import generate_world, json_digest
from procure_iq.features.settings import FeatureSettings, load_feature_settings
from procure_iq.features.storage import build_features
from procure_iq.forecast.settings import ForecastSettings, load_forecast_settings
from procure_iq.opportunity.evaluation import evaluate_ranking
from procure_iq.opportunity.settings import load_opportunity_settings
from procure_iq.pipelines.rank import load_inputs, preview_ranking, rank_opportunities, verify_ranking
from procure_iq.pipelines.train import train_forecasts
from procure_iq.simulate.market import read_rows
from procure_iq.simulate.settings import load_backtest_settings

ROOT = Path(__file__).resolve().parents[2]


class RankingPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.config = load_config(ROOT/"configs/default.yaml")
        raw = load_simulator_settings(ROOT/"configs/simulator.yaml").model_dump()
        sim = SimulatorSettings.model_validate(raw | {
            "cities":("Bengaluru","Delhi"),"routes":(("Bengaluru","Delhi"),),
        })
        cls.world = cls.root/"world"
        generate_world(cls.config,sim,cls.world,limit_days=35)
        raw = load_feature_settings(ROOT/"configs/features.yaml").model_dump()
        cls.features = cls.root/"features"
        build_features(cls.world,cls.features,cls.config,FeatureSettings.model_validate(
            raw | {"validation_days":8,"test_days":8},
        ))
        raw = load_forecast_settings(ROOT/"configs/forecast.yaml").model_dump()
        cls.forecasts = cls.root/"forecasts"
        cls.fm = train_forecasts(cls.features,cls.forecasts,cls.config,
                                ForecastSettings.model_validate(raw | {
            "max_iter":2,"min_samples_leaf":2,"threads":1,"walk_forward_folds":0,
            "calibration_min_rows_per_lead":5,
        }),progress=lambda _:None)
        cls.settings = load_opportunity_settings(ROOT/"configs/opportunity.yaml")
        cls.economics = load_backtest_settings(ROOT/"configs/backtest.yaml")
        cls.out = cls.root/"rank"
        cls.manifest = cls.run_rank(cls.out)

    @classmethod
    def run_rank(cls,path):
        return rank_opportunities(cls.world,cls.features,cls.forecasts,path,cls.config,
                                  cls.settings,cls.economics)

    def test_full_cohort_count_and_integrity(self):
        verified = verify_ranking(self.out)
        self.assertEqual(verified["files"],2)
        self.assertEqual(verified["candidate_count"],self.fm["test_prediction_rows"])
        self.assertEqual(self.manifest["qualified_count"]+self.manifest["screened_out_count"],
                         self.manifest["candidate_count"])

    def test_ranking_reproducible_byte_identical(self):
        other = self.root/"rank-repeat"
        m = self.run_rank(other)
        self.assertEqual(self.manifest,m)

    def test_reject_overwrite(self):
        with self.assertRaises(FileExistsError):
            self.run_rank(self.out)

    def test_no_future_data_or_pickle_deserialized(self):
        opened = []
        def checked(path):
            opened.append(path.name)
            self.assertNotIn(path.name,("labels.csv.gz","oracle_outcomes.csv.gz",
                                        "market_observations.csv.gz","booking_records.csv.gz"))
            return read_rows(path)
        with patch("procure_iq.pipelines.rank.read_rows",side_effect=checked), (
            patch("joblib.load",side_effect=AssertionError("no pickle load"))
        ):
            _,_,_,pairs = load_inputs(self.world,self.features,self.forecasts,"USD")
        self.assertEqual(len(pairs),self.fm["test_prediction_rows"])
        self.assertEqual(set(opened),{"catalog.csv.gz","supplier_terms.csv.gz",
                                      "features.csv.gz","test_predictions.csv.gz"})

    def test_mismatched_lineage_rejected_even_with_valid_hash(self):
        bad = self.root/"bad-forecast"
        shutil.copytree(self.forecasts,bad)
        path = bad/"forecast_manifest.json"
        manifest = json.loads(path.read_text())
        manifest.pop("forecast_id")
        manifest["feature_set_id"] = "a"*64
        manifest["forecast_id"] = json_digest(manifest)
        path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError,"lineage mismatch"):
            load_inputs(self.world,self.features,bad,"USD")

    def test_output_tamper_rejected(self):
        other = self.root/"bad-rank"
        shutil.copytree(self.out,other)
        with (other/"daily_summary.csv").open("ab") as handle:
            handle.write(b"tampered")
        with self.assertRaisesRegex(ValueError,"integrity mismatch"):
            verify_ranking(other)

    def test_preview_only_one_cutoff_and_valid_rank(self):
        rows = preview_ranking(self.out,3)
        self.assertLessEqual(len(rows),3)
        self.assertLessEqual(len({r["observed_at"] for r in rows}),1)
        self.assertEqual([int(r["rank"]) for r in rows],list(range(1,len(rows)+1)))

    def test_all_candidates_audited_no_label_fields(self):
        rows = list(read_rows(self.out/"opportunities.csv.gz"))
        self.assertEqual(len(rows),self.fm["test_prediction_rows"])
        self.assertEqual(len({r["row_id"] for r in rows}),len(rows))
        for row in rows:
            self.assertNotIn("remaining_net_confirmed",row)
            self.assertNotIn("future_weighted_market_quote",row)
            if row["qualified"]=="True":
                self.assertGreaterEqual(int(row["evaluated_units"]),int(row["min_lot"]))
                self.assertLessEqual(int(row["evaluated_units"]),int(row["max_units"]))
            else:
                self.assertTrue(row["reasons"])

    def test_separate_evaluation_reconciles_without_changing_ranks(self):
        verified = verify_ranking(self.out)
        result = evaluate_ranking(self.out,self.features,self.root/"evaluation")
        self.assertEqual(result["ranking_id"],verified["ranking_id"])
        self.assertEqual(result["qualified"]["rows"],verified["qualified_count"])
        evaluated = (result["qualified"]["rows"]+result["screened_out_feasible"]["rows"]+
                     result["infeasible_rows_not_evaluated"])
        self.assertEqual(evaluated,verified["candidate_count"])
        self.assertEqual(result["top_rank_per_qualified_snapshot"]["rows"],
                         result["current_quote_margin_top_per_same_snapshot"]["rows"])
        self.assertEqual(result["top_rank_per_qualified_snapshot"]["rows"],
                         result["median_forecast_roi_top_per_same_snapshot"]["rows"])
        self.assertEqual(verify_ranking(self.out),verified)

    def test_plan_from_verified_ranking_and_tamper_detection(self):
        from procure_iq.optimize.settings import load_optimizer_settings
        from procure_iq.pipelines.plan import run_plan, verify_plan, preview_plan
        settings = load_optimizer_settings(ROOT/"configs/optimizer.yaml")
        output = self.root/"plan"
        report = run_plan(self.out,output,self.config,self.settings,self.economics,settings)
        self.assertEqual(report["ranking_id"],self.manifest["ranking_id"])
        self.assertEqual(verify_plan(output)["plan_count"],1)
        plan = preview_plan(output)
        self.assertTrue(plan["portfolio"]["stop_loss"]["within_modeled_limit"])
        self.assertFalse(plan["portfolio"]["stop_loss"]["live_stop_loss_enforced"])
        from procure_iq.optimize.evaluation import evaluate_plan
        outcome = evaluate_plan(output,self.features,self.root/"plan-evaluation.json")
        self.assertEqual(outcome["plan_id"],report["plan_id"])
        self.assertEqual(len(outcome["alternatives"]),1)
        self.assertEqual(verify_plan(output)["plan_id"],report["plan_id"])
        with self.assertRaises(FileExistsError):
            run_plan(self.out,output,self.config,self.settings,self.economics,settings)
        with (output/"plans.json").open("ab") as handle:
            handle.write(b"tampered")
        with self.assertRaisesRegex(ValueError,"integrity mismatch"):
            verify_plan(output)

    def test_plan_sweep_no_future_labels_or_pickle(self):
        from decimal import Decimal
        from procure_iq.optimize.settings import load_optimizer_settings
        from procure_iq.pipelines.plan import run_plan, verify_plan, preview_plan
        settings = load_optimizer_settings(ROOT/"configs/optimizer.yaml").model_copy(
            update={"budget_multipliers":(Decimal(".25"),Decimal(1),Decimal(3))}
        )
        seen = []
        def checked(path):
            seen.append(path.name)
            self.assertEqual(path.name,"opportunities.csv.gz")
            return read_rows(path)
        output = self.root/"sweep"
        with patch("procure_iq.pipelines.plan.read_rows",side_effect=checked), (
            patch("joblib.load",side_effect=AssertionError("no pickle load"))
        ):
            result = run_plan(self.out,output,self.config,self.settings,self.economics,settings,
                              budget_sweep=True)
        self.assertEqual(seen,["opportunities.csv.gz"])
        self.assertEqual(result["plan_count"],3)
        self.assertEqual(verify_plan(output)["files"],3)
        self.assertEqual(Decimal(preview_plan(output,Decimal(250000))["budget"]),Decimal(250000))

    def test_plan_unknown_cutoff_rejected(self):
        from datetime import date
        from procure_iq.pipelines.plan import load_snapshot
        with self.assertRaisesRegex(ValueError,"no verified ranking snapshot"):
            load_snapshot(self.out,date(1900,1,1),"USD")

    def test_playbook_publish_verify_and_source_reconciliation(self):
        from datetime import datetime, timezone
        from decimal import Decimal
        from procure_iq.optimize.settings import load_optimizer_settings
        from procure_iq.pipelines.plan import run_plan, preview_plan
        from procure_iq.playbook.settings import load_playbook_settings
        from procure_iq.playbook.storage import publish_playbook, verify_playbook
        from procure_iq.playbook.schema import PlaybookDocument
        from procure_iq.data.sources.priors import hash_file

        plan_dir = self.root/"pb-plan"
        settings = load_optimizer_settings(ROOT/"configs/optimizer.yaml")
        run_plan(self.out,plan_dir,self.config,self.settings,self.economics,settings)
        policy = load_playbook_settings(ROOT/"configs/playbook.yaml")
        output = self.root/"pb"
        generated = datetime(2027,1,1,tzinfo=timezone.utc)
        with patch("procure_iq.optimize.cvar_milp.milp",side_effect=AssertionError("no solver")), (
            patch("joblib.load",side_effect=AssertionError("no pickle"))
        ):
            result = publish_playbook(plan_dir,output,policy,generated_at=generated)
        self.assertFalse(result["execution_authorized"])
        self.assertEqual(verify_playbook(output,plan_dir)["files"],3)
        doc = PlaybookDocument.model_validate_json((output/"playbook.json").read_text())
        source = preview_plan(plan_dir)
        self.assertEqual(doc.capital_used,Decimal(source["portfolio"]["capital_used"]))
        self.assertEqual([(p.row_id,p.proposed_units) for p in doc.positions],
                         [(p["row_id"],p["units"]) for p in source["positions"]])
        self.assertTrue((output/"playbook.pdf").read_bytes().startswith(b"%PDF-"))
        with self.assertRaises(FileExistsError):
            publish_playbook(plan_dir,output,policy)
        # Rehash a semantically altered document: hash check alone must not accept this.
        altered = self.root/"pb-altered"
        shutil.copytree(output,altered)
        path = altered/"playbook.json"
        data = json.loads(path.read_text())
        data["assumptions"].append("unverified assumption")
        path.write_text(json.dumps(data),encoding="utf-8")
        mpath = altered/"playbook_manifest.json"
        manifest = json.loads(mpath.read_text())
        manifest.pop("playbook_id")
        manifest["files"]["playbook.json"]={"bytes":path.stat().st_size,"sha256":hash_file(path)}
        manifest["playbook_id"]=json_digest(manifest)
        mpath.write_text(json.dumps(manifest),encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"reconciliation"):
            verify_playbook(altered,plan_dir)
        with (output/"playbook.pdf").open("ab") as handle:
            handle.write(b"tampered")
        with self.assertRaisesRegex(ValueError,"integrity mismatch"):
            verify_playbook(output,plan_dir)

    def test_playbook_empty_portfolio_and_budget_selection(self):
        from decimal import Decimal
        from procure_iq.optimize.budget_sweep import with_budget
        from procure_iq.optimize.settings import load_optimizer_settings
        from procure_iq.pipelines.plan import run_plan
        from procure_iq.playbook.settings import load_playbook_settings
        from procure_iq.playbook.storage import publish_playbook, verify_playbook
        from procure_iq.playbook.builder import build_document
        plan_dir = self.root/"pb-empty-plan"
        optimizer = load_optimizer_settings(ROOT/"configs/optimizer.yaml")
        config = with_budget(self.config,Decimal(1))
        run_plan(self.out,plan_dir,config,self.settings,self.economics,optimizer)
        policy = load_playbook_settings(ROOT/"configs/playbook.yaml")
        output = self.root/"pb-empty"
        result = publish_playbook(plan_dir,output,policy)
        doc = build_document(plan_dir,policy)
        self.assertEqual(result["positions"],0)
        self.assertEqual(doc.status,"no_prebuy_selected")
        self.assertEqual(doc.unspent_capital,Decimal(1))
        self.assertEqual(verify_playbook(output,plan_dir)["positions"],0)
        with self.assertRaisesRegex(ValueError,"exact requested budget"):
            build_document(plan_dir,policy,budget=Decimal(2))

    def test_live_replay_source_and_semantic_verification(self):
        from procure_iq.data.sources.priors import hash_file
        from procure_iq.optimize.settings import load_optimizer_settings
        from procure_iq.pipelines.replay import run_live_replay, verify_replay
        from procure_iq.simulate.replay_settings import ReplaySettings

        output = self.root/"replay"
        opt = load_optimizer_settings(ROOT/"configs/optimizer.yaml")
        run = run_live_replay(self.out,self.features,output,self.config,self.settings,
                              self.economics,opt,ReplaySettings(),days=3)
        self.assertEqual(run["ranking_id"],self.manifest["ranking_id"])
        self.assertFalse(run["execution_authorized"])
        with patch("procure_iq.simulate.replay.allocate",side_effect=AssertionError("no solver during verify")), (
            patch("joblib.load",side_effect=AssertionError("no pickle load"))):
            receipt = verify_replay(output,self.out,self.features)
        self.assertEqual(receipt["files"],5)
        self.assertTrue(receipt["semantic_reconciled"])
        self.assertEqual(receipt["replay_id"],run["replay_id"])
        with self.assertRaises(FileExistsError):
            run_live_replay(self.out,self.features,output,self.config,self.settings,
                            self.economics,opt,ReplaySettings(),days=3)
        # Attack both file and manifest digest: independent ledger reconstruction still fails.
        changed = self.root/"replay-rehashed"
        shutil.copytree(output,changed)
        path = changed/"summary.json"
        summary = json.loads(path.read_text())
        summary["incremental_profit"] = "99999999"
        path.write_text(json.dumps(summary),encoding="utf-8")
        mpath = changed/"replay_manifest.json"
        manifest = json.loads(mpath.read_text())
        manifest.pop("replay_id")
        manifest["files"]["summary.json"]={"bytes":path.stat().st_size,"sha256":hash_file(path)}
        manifest["replay_id"]=json_digest(manifest)
        mpath.write_text(json.dumps(manifest),encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"reconciliation"):
            verify_replay(changed,self.out,self.features)
        with (output/"events.jsonl").open("ab") as handle:
            handle.write(b"tampered")
        with self.assertRaisesRegex(ValueError,"integrity mismatch"):
            verify_replay(output,self.out,self.features)

    def test_live_replay_rejects_wrong_source_lineage(self):
        from procure_iq.pipelines.replay import load_sources

        bad = self.root/"replay-bad-features"
        shutil.copytree(self.features,bad)
        path = bad/"feature_manifest.json"
        manifest = json.loads(path.read_text())
        manifest.pop("feature_set_id")
        manifest["dataset_id"] = "a"*64
        manifest["feature_set_id"] = json_digest(manifest)
        path.write_text(json.dumps(manifest),encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"lineage"):
            load_sources(self.out,bad,"USD")

    def dashboard_workspace(self, name):
        from fastapi.testclient import TestClient
        from procure_iq.api.main import create_app

        root = self.root/name
        shutil.copytree(ROOT/"configs",root/"configs")
        shutil.copytree(self.out,root/"data/processed/opportunities/ranking-v1")
        shutil.copytree(self.features,root/"data/processed/features-v1")
        return root,TestClient(create_app(root,test_mode=True))

    def test_dashboard_verified_opportunity_filters_and_asof_history(self):
        root, client = self.dashboard_workspace("dashboard-rank")
        status = client.get("/api/v1/status").json()
        self.assertTrue(status["planner_available"])
        snapshot = status["ranking"]["cutoffs"][0]
        result = client.get("/api/v1/opportunities",params={"as_of":snapshot,"limit":2,"disposition":"all"})
        self.assertEqual(result.status_code,200)
        page=result.json()
        self.assertEqual(len(page["rows"]),2)
        row=page["rows"][0]
        filters={"as_of":snapshot,"product_type":row["product_type"],"city":row["city"],"disposition":"all","limit":100}
        data=client.get("/api/v1/opportunities",params=filters).json()
        self.assertTrue(all(r["product_type"]==row["product_type"] and r["city"]==row["city"] for r in data["rows"]))
        forecast=client.get("/api/v1/forecasts",params={"row_id":row["row_id"]}).json()
        self.assertEqual(forecast["selected"],row)
        self.assertTrue(all(r["observed_at"]<=row["observed_at"] and r["product_id"]==row["product_id"]
                            and r["service_date"]==row["service_date"] for r in forecast["history"]))
        # Modify a ranking file AFTER the verified cache was populated.
        with (root/"data/processed/opportunities/ranking-v1/daily_summary.csv").open("ab") as handle:
            handle.write(b"tampered")
        self.assertEqual(client.get("/api/v1/opportunities",params={"as_of":snapshot}).status_code,409)
        self.assertFalse(client.get("/api/v1/status").json()["planner_available"])

    def test_grouped_explanation_real_model_and_read_only_api(self):
        from procure_iq.explain.artifact import calculate, publish, ranking_rows, verify_payload, DEFAULT
        from decimal import Decimal

        root, client = self.dashboard_workspace("dashboard-explanation")
        manifest, rows = ranking_rows(self.out)
        row_id = next(iter(rows))
        payload = calculate(self.out, self.features, self.forecasts, requested=[row_id], trust=True)
        self.assertEqual(payload["explanation_id"], calculate(self.out, self.features, self.forecasts,
                         requested=[row_id], trust=True)["explanation_id"])
        # Before publishing, decision gates are still available without loading a model.
        with patch("joblib.load", side_effect=AssertionError("API must never load pickle")):
            url = "/api/v1/explanations/opportunity"
            before = client.get(url, params={"row_id":row_id})
            self.assertEqual(before.status_code,200,before.text)
            self.assertEqual(before.json()["attribution_status"],"not_generated")
            publish(root/DEFAULT,payload)
            ident, entries = verify_payload(root/DEFAULT,manifest,rows)
            self.assertEqual(ident,payload["explanation_id"])
            self.assertIn(row_id,entries)
            after = client.get(url,params={"row_id":row_id})
            self.assertEqual(after.status_code,200,after.text)
            doc = after.json()
            self.assertEqual(doc["attribution_status"],"available")
            self.assertEqual(set(doc["reasons"]),{g["code"] for g in doc["gates"] if g["status"]=="failed"})
            self.assertFalse(doc["execution_authorized"])
            self.assertEqual(client.get(url,params={"row_id":"nonexistent"}).status_code,404)
            rejected = next(r for r in rows.values() if r["qualified"]=="False")
            rejected_doc = client.get(url,params={"row_id":rejected["row_id"]}).json()
            self.assertFalse(rejected_doc["qualified"])
            self.assertTrue(rejected_doc["reasons"])
            (root/DEFAULT).write_text("{}")
            self.assertEqual(client.get(url,params={"row_id":row_id}).status_code,409)

    def test_secured_planner_can_generate_verified_draft_viewer_cannot(self):
        from fastapi.testclient import TestClient
        from procure_iq.api.main import create_app
        from procure_iq.api.access import init_access
        root,_=self.dashboard_workspace("dashboard-secure")
        init_access(root/".private")
        keys=json.loads((root/".private/credentials.json").read_text())
        client=TestClient(create_app(root,test_mode=True,auth_mode="required",
                                     access_path=root/".private/access.json"))
        viewer=("viewer",keys["viewer"])
        planner=("planner",keys["planner"])
        self.assertEqual(client.get("/ready").status_code,200)
        first=client.get("/api/v1/status",auth=viewer).json()["ranking"]["cutoffs"][0]
        body={"budget":"5000","risk_profile":"balanced","as_of":first}
        self.assertEqual(client.post("/api/v1/plans",json=body,auth=viewer).status_code,403)
        result=client.post("/api/v1/plans",json=body,auth=planner)
        self.assertEqual(result.status_code,201,result.text)
        self.assertFalse(result.json()["execution_authorized"])
        self.assertEqual(client.get(result.json()["download_url"],auth=viewer).status_code,200)

    def test_dashboard_generates_real_plan_and_pdf_persists_after_restart(self):
        from decimal import Decimal
        from fastapi.testclient import TestClient
        from procure_iq.api.main import create_app
        from procure_iq.playbook.storage import verify_playbook

        root, client=self.dashboard_workspace("dashboard-plan")
        first=client.get("/api/v1/status").json()["ranking"]["cutoffs"][0]
        body={"budget":"5000","risk_profile":"conservative","as_of":first}
        with patch("joblib.load",side_effect=AssertionError("no pickle load")):
            response=client.post("/api/v1/plans",json=body)
        self.assertEqual(response.status_code,201,response.text)
        result=response.json()
        pb=result["playbook"]
        self.assertEqual(Decimal(pb["budget"]),Decimal(5000))
        self.assertEqual(pb["risk_profile"],"conservative")
        self.assertEqual(Decimal(pb["risk"]["stop_loss_target"]),Decimal(250))
        self.assertFalse(result["execution_authorized"])
        self.assertTrue(all(Decimal(c["headroom"])>=0 for c in result["explanation"]["constraints"]))
        self.assertLessEqual(Decimal(pb["capital_used"]),Decimal(5000))
        run=root/"data/processed/dashboard/runs"/result["run_id"]
        self.assertEqual(verify_playbook(run/"playbook",run/"plan")["playbook_id"],result["playbook_id"])
        pdf=client.get(result["download_url"])
        self.assertEqual(pdf.status_code,200)
        self.assertTrue(pdf.content.startswith(b"%PDF-"))
        restarted=TestClient(create_app(root,test_mode=True))
        self.assertIn(result["run_id"],restarted.get("/api/v1/status").json()["saved_runs"])
        self.assertEqual(restarted.get("/api/v1/plans/"+result["run_id"]).json(),result)
        with (run/"playbook"/"playbook.pdf").open("ab") as handle:
            handle.write(b"tampered")
        self.assertEqual(client.get(result["download_url"]).status_code,409)

    def test_dashboard_replay_semantic_verification_and_tamper(self):
        from procure_iq.optimize.settings import load_optimizer_settings
        from procure_iq.pipelines.replay import run_live_replay
        from procure_iq.simulate.replay_settings import ReplaySettings

        root,client=self.dashboard_workspace("dashboard-replay")
        path=root/"data/processed/replays/replay-v1"
        run=run_live_replay(root/"data/processed/opportunities/ranking-v1",root/"data/processed/features-v1",
                            path,self.config,self.settings,self.economics,
                            load_optimizer_settings(ROOT/"configs/optimizer.yaml"),ReplaySettings(),days=3)
        with patch("procure_iq.simulate.replay.allocate",side_effect=AssertionError("no new solve during replay read")):
            response=client.get("/api/v1/replays/standard")
        self.assertEqual(response.status_code,200,response.text)
        data=response.json()
        self.assertTrue(data["semantic_reconciled"])
        self.assertEqual(data["replay_id"],run["replay_id"])
        self.assertEqual(data["summary"]["days"],len(data["daily"]))
        self.assertEqual(data["summary"]["terminal_open_positions"],0)
        self.assertFalse(data["execution_authorized"])
        with (path/"summary.json").open("ab") as handle:
            handle.write(b"tampered")
        self.assertEqual(client.get("/api/v1/replays/standard").status_code,409)

    def test_event_scout_verified_and_reproducible_without_labels(self):
        from procure_iq.agents.event_scout.contracts import ScoutSettings
        from procure_iq.agents.event_scout.storage import publish, verify

        out=self.root/"scout"
        opened=[]
        def checked(path):
            opened.append(path.name)
            self.assertIn(path.name,("catalog.csv.gz","events.csv.gz","opportunities.csv.gz"))
            return read_rows(path)
        with patch("procure_iq.agents.event_scout.scout.read_rows",side_effect=checked), (
            patch("joblib.load",side_effect=AssertionError("no pickle load"))
        ):
            manifest=publish(self.world,self.out,out,ScoutSettings())
            receipt,snapshots=verify(out,self.world,self.out)
        self.assertTrue(receipt["semantic_reconciled"])
        self.assertEqual(receipt["candidate_rows"],self.manifest["candidate_count"])
        self.assertEqual(len(snapshots),self.manifest["snapshot_count"])
        self.assertEqual(set(opened),{"catalog.csv.gz","events.csv.gz","opportunities.csv.gz"})
        other=self.root/"scout-repeat"
        self.assertEqual(manifest,publish(self.world,self.out,other,ScoutSettings()))
        with self.assertRaises(FileExistsError):
            publish(self.world,self.out,out,ScoutSettings())

    def test_event_scout_rejects_rehashed_semantic_forgery(self):
        from procure_iq.agents.event_scout.contracts import ScoutSettings
        from procure_iq.agents.event_scout.storage import publish, verify, file_meta

        out=self.root/"scout-forged"
        manifest=publish(self.world,self.out,out,ScoutSettings())
        path=out/"watchlist.json"
        doc=json.loads(path.read_text())
        doc[min(doc)]["unique_affected_rows"]+=1
        path.write_text(json.dumps(doc))
        manifest.pop("scout_id")
        manifest["files"]=file_meta(out)
        manifest["scout_id"]=json_digest(manifest)
        (out/"scout_manifest.json").write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError,"semantic reconciliation"):
            verify(out,self.world,self.out)

    def test_event_scout_api_cache_and_missing_source_boundary(self):
        from procure_iq.agents.event_scout.contracts import ScoutSettings
        from procure_iq.agents.event_scout.storage import publish

        root,client=self.dashboard_workspace("dashboard-events")
        world=root/"data/synthetic/world-v1"
        shutil.copytree(self.world,world)
        out=root/"data/processed/events/scout-v1"
        rank=root/"data/processed/opportunities/ranking-v1"
        day=client.get("/api/v1/status").json()["ranking"]["cutoffs"][0]
        self.assertEqual(client.get("/api/v1/events",params={"as_of":day}).status_code,404)
        manifest=publish(world,rank,out,ScoutSettings())
        self.assertTrue(client.get("/api/v1/status").json()["event_scout_present"])
        response=client.get("/api/v1/events",params={"as_of":day})
        self.assertEqual(response.status_code,200,response.text)
        view=response.json()
        self.assertEqual(view["scout_id"],manifest["scout_id"])
        self.assertFalse(view["forecasts_modified"])
        self.assertFalse(view["execution_authorized"])
        self.assertEqual(client.get("/api/v1/events",params={"as_of":"2000-01-01"}).status_code,404)
        with (out/"watchlist.json").open("ab") as handle:
            handle.write(b"tampered")
        self.assertEqual(client.get("/api/v1/events",params={"as_of":day}).status_code,409)
