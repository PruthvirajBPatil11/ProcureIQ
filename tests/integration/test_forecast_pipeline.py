import json
from pathlib import Path
import shutil
import tempfile
import unittest

import numpy as np
import pandas as pd

from procure_iq.core.config import load_config
from procure_iq.data.simulator.settings import SimulatorSettings, load_simulator_settings
from procure_iq.data.simulator.storage import generate_world
from procure_iq.features.settings import FeatureSettings, load_feature_settings
from procure_iq.features.storage import build_features
from procure_iq.forecast.bundle import PREDICTION_COLUMNS, load_local_bundle
from procure_iq.forecast.data import load_forecast_data, selection_calibration
from procure_iq.forecast.settings import ForecastSettings, load_forecast_settings
from procure_iq.pipelines.train import train_forecasts, verify_forecasts

ROOT = Path(__file__).resolve().parents[2]


class ForecastPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.config = load_config(ROOT/"configs/default.yaml")
        raw = load_simulator_settings(ROOT/"configs/simulator.yaml").model_dump()
        sim = SimulatorSettings.model_validate(raw | {
            "cities": ("Bengaluru","Delhi"), "routes": (("Bengaluru","Delhi"),),
        })
        cls.world = cls.root/"world"
        generate_world(cls.config,sim,cls.world,limit_days=35)
        raw = load_feature_settings(ROOT/"configs/features.yaml").model_dump()
        cls.features = cls.root/"features"
        build_features(cls.world,cls.features,cls.config,FeatureSettings.model_validate(
            raw | {"validation_days":8,"test_days":8},
        ))
        raw = load_forecast_settings(ROOT/"configs/forecast.yaml").model_dump()
        cls.settings = ForecastSettings.model_validate(raw | {
            "max_iter":2,"min_samples_leaf":2,"threads":1,"walk_forward_folds":0,
            "calibration_min_rows_per_lead":5,
        })
        cls.out = cls.root/"forecasts"
        cls.manifest = train_forecasts(cls.features,cls.out,cls.config,cls.settings,
                                       progress=lambda _: None)
        cls.data = load_forecast_data(cls.features)
        cls.metrics = json.loads((cls.out/"metrics.json").read_text())

    def test_integrity_and_counts(self):
        verified = verify_forecasts(self.out)
        self.assertEqual(verified["files"],3)
        self.assertEqual(self.manifest["test_prediction_rows"],len(self.data.positions("test")))
        self.assertEqual(sum(self.metrics["counts"].values())+
                         self.metrics["purged_rows_excluded"],len(self.data.frame))

    def test_calibration_service_dates_disjoint(self):
        a,b,_ = selection_calibration(self.data,self.settings.calibration_fraction)
        self.assertFalse(set(self.data.frame.iloc[a]["service_date"]) &
                         set(self.data.frame.iloc[b]["service_date"]))
        self.assertLess(self.data.labels.iloc[a]["label_available_at"].max(),
                        self.data.labels.iloc[b]["label_available_at"].min())

    def test_predicted_values_and_no_label_columns(self):
        pred = pd.read_csv(self.out/"test_predictions.csv.gz")
        self.assertEqual(len(pred),self.manifest["test_prediction_rows"])
        self.assertTrue(pred["row_id"].is_unique)
        self.assertTrue(pred["service_date"].str.fullmatch(r"\d{4}-\d{2}-\d{2}").all())
        self.assertTrue(pd.api.types.is_integer_dtype(pred["lead_days"]))
        self.assertNotIn("remaining_net_confirmed",pred.columns)
        self.assertNotIn("future_cancellation_share",pred.columns)
        for task in ("demand","price"):
            self.assertTrue((pred[f"{task}_p10"]<=pred[f"{task}_p50"]).all())
            self.assertTrue((pred[f"{task}_p50"]<=pred[f"{task}_p90"]).all())
        cap = self.data.features(self.data.positions("test"))["remaining_capacity"].to_numpy()
        self.assertTrue((pred["demand_p90"]<=cap).all())
        self.assertTrue(pred["cancellation_share"].between(0,1).all())

    def test_pickle_requires_explicit_trust_and_reloads_predictions(self):
        with self.assertRaisesRegex(ValueError,"explicit trust"):
            load_local_bundle(self.out)
        bundle = load_local_bundle(self.out,trust_local_artifact=True)
        a = self.data.features(self.data.positions("test")[:5])
        pred = bundle.predict(a)
        saved = pd.read_csv(self.out/"test_predictions.csv.gz",nrows=5)
        np.testing.assert_allclose(pred.to_numpy(),saved[list(PREDICTION_COLUMNS)].to_numpy(),
                                   atol=1e-6)

    def test_no_overwrite(self):
        with self.assertRaises(FileExistsError):
            train_forecasts(self.features,self.out,self.config,self.settings)

    def test_tamper_detected_without_deserialization(self):
        bad = self.root/"bad"
        shutil.copytree(self.out,bad)
        with (bad/"models.joblib").open("ab") as handle:
            handle.write(b"tampered")
        with self.assertRaisesRegex(ValueError,"integrity mismatch"):
            verify_forecasts(bad)

    def test_selection_scores_match_winners(self):
        for task, candidates in self.metrics["candidate_selection"].items():
            metric = self.metrics["selection_metric"][task]
            winner = self.metrics["selected_models"][task]
            self.assertEqual(candidates[winner][metric],min(m[metric] for m in candidates.values()))
