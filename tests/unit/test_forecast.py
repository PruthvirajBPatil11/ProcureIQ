from pathlib import Path
import unittest

import numpy as np
import pandas as pd

from procure_iq.features.contracts import CATEGORICAL_COLUMNS, MODEL_COLUMNS
from procure_iq.forecast.base import FeatureEncoder, bound_quantiles
from procure_iq.forecast.conformal import LeadConformal, correction
from procure_iq.forecast.data import normalize_inputs
from procure_iq.forecast.metrics import cancellation_metrics, quantile_metrics
from procure_iq.forecast.naive import NaiveQuantile
from procure_iq.forecast.settings import load_forecast_settings

ROOT = Path(__file__).resolve().parents[2]


class ForecastTests(unittest.TestCase):
    def test_feature_allowlist_excludes_targets_and_metadata(self):
        raw = pd.DataFrame({col:["hotel" if col in CATEGORICAL_COLUMNS else 1]
                            for col in MODEL_COLUMNS})
        raw["remaining_net_confirmed"] = 10000
        raw["row_id"] = "ignored"
        result = normalize_inputs(raw)
        self.assertEqual(tuple(result.columns), MODEL_COLUMNS)

    def test_train_only_vocabulary_and_unseen_categories(self):
        a = pd.DataFrame({col:["known" if col in CATEGORICAL_COLUMNS else 1]
                          for col in MODEL_COLUMNS})
        encoder = FeatureEncoder.fit(a)
        b = a.copy()
        b["city"] = "unseen"
        result = encoder.transform(b)
        self.assertTrue(np.isnan(result[0,MODEL_COLUMNS.index("city")]))
        self.assertEqual(encoder.categories["city"],("known",))

    def test_non_crossing_bounded_quantiles(self):
        result = bound_quantiles(np.array([[8,-3,5],[10,2,3]]),np.array([6,4]))
        np.testing.assert_array_equal(result,[[0,5,6],[2,3,4]])

    def test_conformal_widening_and_cap(self):
        pred = np.array([[2.,3.,4.],[2.,3.,4.]])
        y = np.array([1.,6.])
        self.assertEqual(correction(y,pred,.8),2)
        cal = LeadConformal.fit(y,pred,np.array([3,7]),.8,3)
        self.assertEqual(cal.by_lead,{})
        out = cal.apply(pred,np.array([3,7]),np.array([4,5]))
        np.testing.assert_array_equal(out,[[0,3,4],[0,3,5]])

    def test_pinball_coverage_wape(self):
        result = quantile_metrics(np.array([2.,4.]),np.array([[1.,2.,3.],[2.,3.,5.]]),
                                  (.1,.5,.9))
        self.assertAlmostEqual(result["mae"],.5)
        self.assertAlmostEqual(result["wape"],1/6)
        self.assertEqual(result["interval_coverage"],1)
        zero = quantile_metrics(np.zeros(1),np.zeros((1,3)),(.1,.5,.9))
        self.assertIsNone(zero["wape"])

    def test_exposure_weighted_brier(self):
        result = cancellation_metrics(np.array([0.,1.]),np.array([.2,.9]),np.array([3.,1.]))
        self.assertAlmostEqual(result["weighted_brier"],.0325)
        self.assertAlmostEqual(result["observed_share"],.25)

    def test_naive_missing_prior_and_bounds(self):
        frame = pd.DataFrame({"product_type":["hotel","hotel"], "lead_days":[7,7],
                              "prior_year_remaining_net":[np.nan,8.],
                              "remaining_capacity":[3.,2.],
                              "announced_demand_multiplier":[1.,2.]})
        model = NaiveQuantile.fit(frame,np.array([2.,1.]),"demand",(.1,.5,.9),True)
        pred = model.predict(frame)
        self.assertTrue((pred>=0).all())
        self.assertTrue((pred[:,-1]<=frame["remaining_capacity"]).all())

    def test_explicit_settings(self):
        settings = load_forecast_settings(ROOT/"configs/forecast.yaml")
        self.assertEqual(settings.interval_coverage,.8)
        self.assertEqual(settings.walk_forward_folds,2)
