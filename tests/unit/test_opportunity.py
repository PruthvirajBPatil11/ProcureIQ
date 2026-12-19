from datetime import date, datetime, timezone
from decimal import Decimal as D
from pathlib import Path
import unittest

from pydantic import ValidationError

from procure_iq.core.config import load_config
from procure_iq.opportunity.contracts import ForecastPoint, ObservedOpportunity, validate_pair
from procure_iq.opportunity.ranking import rank_snapshot
from procure_iq.opportunity.scoring import scenario_profit, score_opportunity
from procure_iq.opportunity.settings import OpportunitySettings, load_opportunity_settings
from procure_iq.simulate.settings import load_backtest_settings

ROOT = Path(__file__).resolve().parents[2]


def fixture(product_id="hotel-1", **overrides):
    raw = {
        "product_id":product_id,"row_id":f"{product_id}:2026-10-14:14",
        "service_date":date(2026,10,14),"observed_at":datetime(2026,9,30,tzinfo=timezone.utc),
        "currency":"USD","product_type":"hotel","lead_days":14,"city":"Bengaluru",
        "supplier":"synthetic","rate_plan":"BB","capacity":100,"confirmed":40,
        "remaining_capacity":60,"market_quote":"150","supplier_quote":"70",
        "known_event_count":1,"current_searches":120,"current_bookings":40,
        "comparison_available":True,"pace_vs_prior_year_ratio":"1.2",
        "contract_min_lot":10,"salvage_share":"0",
    } | overrides
    obs = ObservedOpportunity.model_validate(raw)
    fc = ForecastPoint.model_validate({k:getattr(obs,k) for k in ForecastPoint.model_fields
                                       if hasattr(obs,k)} | {
        "demand_p10":D(30),"demand_p50":D(40),"demand_p90":D(50),
        "price_p10":D(130),"price_p50":D(150),"price_p90":D(180),
        "cancellation_share":D(".05"),
    })
    return obs,fc


class OpportunityTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT/"configs/default.yaml")
        self.economics = load_backtest_settings(ROOT/"configs/backtest.yaml")
        self.settings = load_opportunity_settings(ROOT/"configs/opportunity.yaml")

    def score(self, o, f, config=None):
        return score_opportunity(o,f,config or self.config,self.economics,self.settings)

    def test_grid_cash_incremental_accounting(self):
        g = scenario_profit(10,8,D("120"),D("100"),D("20"),D(".10"),D(".2"))
        self.assertEqual(g.sold_units,8)
        self.assertEqual(g.cash_profit,D(0))
        self.assertEqual(g.incremental_profit,D(-96))

    def test_profitable_minimum_lot(self):
        o,f = fixture()
        s = self.score(o,f)
        self.assertFalse(s.reasons)
        self.assertEqual(s.evaluated_units,10)
        self.assertEqual(s.unit_cost,D("63.00"))
        self.assertEqual(s.financed_unit_cost,D("63.24"))
        self.assertEqual(s.addressable_p10,10)
        self.assertEqual(s.addressable_p50,14)
        self.assertEqual(s.committed_capital,D("632.40"))
        self.assertEqual(s.expected_sell_through,1)
        self.assertEqual(s.loss_weight,0)
        self.assertGreater(s.expected_incremental_profit,0)

    def test_independent_grid_reconciles_exact_hand_calculation(self):
        o,f = fixture()
        f = f.model_copy(update={"demand_p10":D(0),"demand_p50":D(20),"demand_p90":D(50)})
        s = self.score(o,f)
        # Demand states sell 0,7,10 at an independently weighted average net quote.
        net = D("123.50")-D("12.35")
        net *= D(".2")
        net += (D("142.50")-D("14.25"))*D(".6")
        net += (D("171.00")-D("17.10"))*D(".2")
        expected = net*(0*D(".2")+7*D(".6")+10*D(".2"))-D("632.40")
        self.assertEqual(s.expected_incremental_profit,expected.quantize(D(".01")))
        self.assertEqual(s.expected_sell_through,D(".62"))
        self.assertIn("median_sell_through_below_hurdle",s.reasons)

    def test_cancellation_not_deducted_twice(self):
        o,f = fixture()
        a = self.score(o,f)
        b = self.score(o,f.model_copy(update={"cancellation_share":D(".40")}))
        self.assertEqual(a.expected_incremental_profit,b.expected_incremental_profit)
        self.assertEqual(a.addressable_p50,b.addressable_p50)
        self.assertIn("cancellation_share_above_limit",b.reasons)

    def test_zero_capacity_screened_without_economics(self):
        o,f = fixture(confirmed=100,remaining_capacity=0)
        f = f.model_copy(update={"demand_p10":D(0),"demand_p50":D(0),"demand_p90":D(0)})
        s = self.score(o,f)
        self.assertEqual(s.evaluated_units,0)
        self.assertIsNone(s.expected_incremental_profit)
        self.assertIn("insufficient_capacity",s.reasons)

    def test_tiny_budget_cannot_buy_min_lot(self):
        o,f = fixture()
        budget = self.config.budget.model_copy(update={"amount":D(100)})
        s = self.score(o,f,self.config.model_copy(update={"budget":budget}))
        self.assertIn("insufficient_budget",s.reasons)
        self.assertIn("single_city_cap",s.reasons)
        self.assertEqual(s.evaluated_units,0)

    def test_contract_minimum_overrides_policy(self):
        o,f = fixture(contract_min_lot=20)
        self.assertEqual(self.score(o,f).evaluated_units,20)

    def test_policy_minimum_overrides_contract(self):
        o,f = fixture(contract_min_lot=2)
        self.assertEqual(self.score(o,f).min_lot,10)

    def test_negative_all_scenarios_rejected(self):
        o,f = fixture(supplier_quote="300")
        s = self.score(o,f)
        self.assertEqual(s.loss_weight,1)
        self.assertIn("loss_weight_above_limit",s.reasons)
        self.assertIn("roi_below_hurdle",s.reasons)

    def test_risk_aversion_penalizes_downside(self):
        o,f = fixture()
        f = f.model_copy(update={"demand_p10":D(0)})
        balanced = self.score(o,f)
        conservative = self.score(o,f,load_config(ROOT/"configs/default.yaml",
                                  ROOT/"configs/risk_profiles/conservative.yaml"))
        self.assertGreater(balanced.risk_adjusted_roi,conservative.risk_adjusted_roi)
        self.assertEqual(balanced.loss_weight,conservative.loss_weight)

    def test_rank_is_per_snapshot_and_stable_under_shuffle(self):
        a,fa = fixture("b")
        b,fb = fixture("a")
        rows = [(a,fa,self.score(a,fa)),(b,fb,self.score(b,fb))]
        for batch in (rows,list(reversed(rows))):
            result = rank_snapshot(batch)
            self.assertEqual([r.observation.product_id for r in result],["a","b"])
            self.assertEqual([r.rank for r in result],[1,2])
        with self.assertRaisesRegex(ValueError,"duplicate"):
            rank_snapshot([rows[0],rows[0]])

    def test_rank_across_cutoffs_rejected(self):
        a,fa = fixture()
        b,fb = fixture("hotel-2")
        b = b.model_copy(update={"observed_at":datetime(2026,10,1,tzinfo=timezone.utc)})
        with self.assertRaisesRegex(ValueError,"different decision timestamps"):
            rank_snapshot([(a,fa,self.score(a,fa)),(b,fb,self.score(a,fa))])

    def test_rejected_rows_have_no_rank(self):
        a,fa = fixture("a",supplier_quote="300")
        b,fb = fixture("b")
        rows = [(a,fa,self.score(a,fa)),(b,fb,self.score(b,fb))]
        result = rank_snapshot(rows)
        self.assertEqual(result[0].rank,1)
        self.assertIsNone(result[1].rank)
        self.assertEqual(result[1].record()["decision"],"screened_out")

    def test_crossing_quantiles_invalid(self):
        _,f = fixture()
        with self.assertRaises(ValidationError):
            ForecastPoint.model_validate(f.model_dump() | {"demand_p10":D(55)})

    def test_mismatched_pair_or_overcapacity_rejected(self):
        o,f = fixture()
        with self.assertRaisesRegex(ValueError,"currency"):
            validate_pair(o,f.model_copy(update={"currency":"INR"}))
        with self.assertRaisesRegex(ValueError,"remaining capacity"):
            validate_pair(o,f.model_copy(update={"demand_p90":D(61)}))

    def test_weights_validation(self):
        with self.assertRaises(ValidationError):
            OpportunitySettings.model_validate(self.settings.model_dump() | {
                "scenario_weights":("0.2","0.5","0.2"),
            })

    def test_flight_requires_departure_and_route(self):
        o,_ = fixture()
        with self.assertRaises(ValidationError):
            ObservedOpportunity.model_validate(o.model_dump() | {"product_type":"flight"})
