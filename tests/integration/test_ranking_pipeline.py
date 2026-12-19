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
