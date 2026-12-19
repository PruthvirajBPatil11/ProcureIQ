from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path
import unittest

from pydantic import ValidationError

from procure_iq.core.config import load_config
from procure_iq.opportunity.scoring import score_opportunity
from procure_iq.opportunity.settings import load_opportunity_settings
from procure_iq.optimize.constraints import Candidate, make_choice
from procure_iq.optimize.scenarios import market_regimes
from procure_iq.pipelines.plan import position_record
from procure_iq.playbook.builder import (
    checkpoint, hotel_inquiries, position_from_source, review_window, select_plan,
)
from procure_iq.playbook.schema import PositionRecommendation, ReviewTrigger
from procure_iq.playbook.settings import PlaybookSettings, load_playbook_settings
from procure_iq.simulate.settings import load_backtest_settings
from tests.unit.test_opportunity import fixture

ROOT = Path(__file__).resolve().parents[2]


class PlaybookTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT/"configs/default.yaml")
        self.settings = load_playbook_settings(ROOT/"configs/playbook.yaml")
        self.screen = load_opportunity_settings(ROOT/"configs/opportunity.yaml")
        self.econ = load_backtest_settings(ROOT/"configs/backtest.yaml")
        self.o,self.f = fixture()
        self.regimes = market_regimes(self.screen,self.config.optimize.scenarios)

    def recommendation(self, q=10):
        score = score_opportunity(self.o,self.f,self.config,self.econ,self.screen)
        c = make_choice(Candidate(self.o,score),q,self.regimes,self.econ)
        row = position_record(c,self.config,self.screen,self.econ,self.regimes)
        return position_from_source(row,self.o,self.f,self.config,self.screen,self.econ,self.settings)

    def test_policy_validation(self):
        with self.assertRaises(ValidationError):
            PlaybookSettings.model_validate(self.settings.model_dump()|{"minimum_sold_share_by_checkpoint":1.1})

    def test_policy_fingerprint(self):
        other = self.settings.model_copy(update={"quote_review_hours":12})
        self.assertNotEqual(self.settings.fingerprint,other.fingerprint)

    def test_quote_deadline_preserves_cutoff_and_caps(self):
        cutoff = self.o.observed_at
        self.assertEqual(review_window(cutoff,self.o.service_date,self.settings),cutoff+timedelta(hours=24))
        self.assertEqual(review_window(cutoff,cutoff.date()+timedelta(days=1),self.settings),
                         cutoff+timedelta(hours=18))

    def test_no_review_window_when_service_buffer_exceeds_lead(self):
        policy = self.settings.model_copy(update={"service_buffer_hours":48})
        self.assertIsNone(review_window(self.o.observed_at,self.o.observed_at.date()+timedelta(days=1),policy))

    def test_zero_buffer_still_before_service(self):
        policy = self.settings.model_copy(update={"service_buffer_hours":0})
        cutoff = self.o.observed_at
        service = cutoff.date()+timedelta(days=1)
        self.assertLess(review_window(cutoff,service,policy).date(),service)

    def test_checkpoint_is_after_decision_and_before_service(self):
        cutoff = self.o.observed_at
        self.assertEqual(checkpoint(cutoff,self.o.service_date,self.settings).date(),date(2026,10,12))
        self.assertEqual(checkpoint(cutoff,cutoff.date()+timedelta(days=2),self.settings).date(),
                         cutoff.date()+timedelta(days=1))
        self.assertIsNone(checkpoint(cutoff,cutoff.date()+timedelta(days=1),self.settings))

    def test_position_preserves_optimizer_economics(self):
        p = self.recommendation()
        self.assertEqual(p.proposed_units,10)
        self.assertEqual(p.committed_capital,D("632.40"))
        self.assertEqual(p.unit_acquisition_cost,D("63"))
        self.assertEqual(p.expected_sell_through,D(1))
        self.assertEqual(p.full_sell_through_scenario_weight,D(1))
        self.assertEqual(p.signals.addressable_units,(10,14,17))
        self.assertTrue(p.approval_required)
        self.assertGreaterEqual(p.acquisition_price_ceiling,p.unit_acquisition_cost)

    def test_checkpoint_target_uses_integer_ceiling(self):
        p = self.recommendation(11)
        trigger = next(t for t in p.exit_triggers if t.code=="sales_checkpoint_shortfall")
        self.assertEqual(trigger.threshold,7)
        self.assertEqual(trigger.evaluate_from.date(),date(2026,10,12))
        self.assertEqual(trigger.state,"proposed_not_monitored")

    def test_changed_quote_even_below_ceiling_requires_reoptimization(self):
        p = self.recommendation()
        t = next(t for t in p.exit_triggers if t.code=="quote_changed")
        self.assertEqual(t.operator,"!=")
        self.assertEqual(t.threshold,p.unit_acquisition_cost)
        self.assertEqual(t.action,"hold_and_reoptimize")

    def test_trigger_gate_uses_screening_config(self):
        p = self.recommendation()
        t = next(t for t in p.exit_triggers if t.code=="cancellation_above_gate")
        self.assertEqual(t.threshold,self.screen.max_predicted_cancellation_share)

    def test_reject_tampered_position_capital(self):
        p = self.recommendation()
        with self.assertRaises(ValidationError):
            PositionRecommendation.model_validate(p.model_dump()|{"committed_capital":D(1)})

    def test_cannot_override_approval_required(self):
        p = self.recommendation()
        with self.assertRaises(ValidationError):
            PositionRecommendation.model_validate(p.model_dump()|{"approval_required":False})

    def test_trigger_numeric_threshold_validation(self):
        with self.assertRaises(ValidationError):
            ReviewTrigger(code="cancellation_above_gate",metric="x",operator=">",threshold=D(2),
                          unit="fraction",action="hold_and_reoptimize",explanation="invalid")

    def test_topup_only_when_prior_year_comparison_available(self):
        o,f = self.o,self.f
        rows = hotel_inquiries([(o,f)],self.config,self.econ,self.screen,self.settings)
        self.assertEqual(rows[0].modes_to_inquire_about,("allotment","top_up"))
        missing = o.model_copy(update={"comparison_available":False,"pace_vs_prior_year_ratio":None})
        rows = hotel_inquiries([(missing,f)],self.config,self.econ,self.screen,self.settings)
        self.assertEqual(rows[0].modes_to_inquire_about,("allotment",))
        self.assertEqual(rows[0].status,"supplier_terms_unconfirmed")

    def test_unconfirmed_inquiry_excludes_small_central_demand(self):
        low = self.f.model_copy(update={"demand_p10":D(0),"demand_p50":D(1)})
        rows = hotel_inquiries([(self.o,low)],self.config,self.econ,self.screen,self.settings)
        self.assertEqual(rows,())

    def test_select_exact_budget_not_nearest(self):
        plans = [{"multiplier":"1","budget":"100"},{"multiplier":"2","budget":"200"}]
        self.assertEqual(select_plan(plans,None)["budget"],"100")
        self.assertEqual(select_plan(plans,D(200))["budget"],"200")
        with self.assertRaisesRegex(ValueError,"exact requested budget"):
            select_plan(plans,D(190))
