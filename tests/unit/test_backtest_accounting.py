from dataclasses import replace
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from pathlib import Path
import unittest

from pydantic import ValidationError

from procure_iq.core.config import AppConfig, load_config
from procure_iq.simulate.contracts import (
    DecisionCandidate, OpportunityKey, Position, Recommendation, SettlementOutcome,
)
from procure_iq.simulate.engine import Portfolio, run_policy
from procure_iq.simulate.market import MarketDataset
from procure_iq.simulate.metrics import summarize
from procure_iq.simulate.policies import LastYearSame, RandomPolicy
from procure_iq.simulate.settings import BacktestSettings, load_backtest_settings
from procure_iq.simulate.settlement import commission, settle

ROOT = Path(__file__).resolve().parents[2]
DAY = date(2026, 1, 1)
UTC = timezone.utc


def candidate(name="a", city="A", day=DAY, max_units=20):
    service = day + timedelta(days=14)
    prior = day - timedelta(days=350)
    return DecisionCandidate(
        key=OpportunityKey(name, service), decision_at=datetime.combine(
            day, datetime.min.time(), UTC,
        ), product_type="hotel", city=city, currency="USD", capacity=30, confirmed=10,
        current_bookings=5, current_searches=20, event_ids="", market_quote=Decimal(150),
        supplier_quote=Decimal(110), unit_cost=Decimal(100), financed_unit_cost=Decimal(101),
        salvage_share=Decimal(0), min_lot=10, max_units=max_units,
        history_service_date=prior, history_available_at=datetime.combine(
            prior, datetime.min.time(), UTC,
        ), history_net_increment=40,
    )


class AccountingTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_backtest_settings(ROOT / "configs/backtest.yaml")
        self.config = load_config(ROOT / "configs/default.yaml")
        self.c = candidate()
        self.o = SettlementOutcome(self.c.key, 30, 20, 7, Decimal("150"))

    def test_golden_incremental_accounting(self):
        result = settle(Position(self.c, 10, "fixture"), self.o, self.settings)
        # 7 x 150 revenue; 10 x 100 acquisition; 10 financing; 7 x 15 lost commission.
        self.assertEqual(result.sold_units, 7)
        self.assertEqual(result.unsold_units, 3)
        self.assertEqual(result.profit, Decimal(40))
        self.assertEqual(result.foregone_commission, Decimal(105))
        self.assertEqual(result.incremental_profit, Decimal(-65))
        self.assertEqual(commission(self.o, self.settings), Decimal(105))

    def test_total_loss_when_no_sale_and_no_salvage(self):
        outcome = replace(self.o, addressable_units=0)
        result = settle(Position(self.c, 10, "fixture"), outcome, self.settings)
        self.assertEqual(result.incremental_profit, Decimal(-1010))

    def test_salvage_only_for_unsold_units(self):
        candidate_with_salvage = replace(self.c, salvage_share=Decimal("0.25"))
        result = settle(Position(candidate_with_salvage, 10, "fixture"), self.o, self.settings)
        self.assertEqual(result.salvage_revenue, Decimal(75))
        self.assertEqual(result.incremental_profit, Decimal(10))

    def test_lot_violations_rejected(self):
        with self.assertRaises(ValueError):
            settle(Position(self.c, 9, "fixture"), self.o, self.settings)

    def test_different_settlement_key_rejected(self):
        with self.assertRaises(ValueError):
            settle(Position(self.c, 10, "fixture"), replace(
                self.o, key=OpportunityKey("other", self.o.key.service_date)
            ), self.settings)

    def test_budget_and_city_cap_overlap(self):
        raw = self.config.model_dump()
        raw["budget"]["amount"] = Decimal(4000)
        raw["optimize"]["max_city_share"] = 0.5
        config = AppConfig.model_validate(raw)
        p = Portfolio(config)
        a, b, c = self.c, candidate("b", "A"), candidate("c", "B")
        recommendations = [Recommendation(x.key, 20, Decimal(0), "fixture") for x in (a,b,c)]
        p.buy((a,b,c), recommendations, DAY)
        self.assertEqual(p.positions[a.key].units, 19)
        self.assertNotIn(b.key, p.positions)
        self.assertEqual(p.positions[c.key].units, 19)
        self.assertLessEqual(p.committed, config.budget.amount)
        self.assertLessEqual(p.city_committed["A"], Decimal(2000))
        self.assertLessEqual(p.city_committed["B"], Decimal(2000))
        self.assertTrue(p.rejected)
        p.release(a.key)
        p.release(c.key)
        self.assertEqual(p.committed, Decimal(0))

    def test_active_position_limit_across_decision_dates(self):
        raw = self.config.model_dump()
        raw["optimize"]["max_active_positions"] = 1
        config = AppConfig.model_validate(raw)
        p = Portfolio(config)
        a, b = self.c, candidate("b", "B", DAY+timedelta(days=1))
        p.buy((a,), (Recommendation(a.key, 10, Decimal(0), "fixture"),), DAY)
        p.buy((b,), (Recommendation(b.key, 10, Decimal(0), "fixture"),), DAY+timedelta(days=1))
        self.assertNotIn(b.key, p.positions)
        self.assertEqual(p.rejected["active_position_cap"], 1)

    def test_future_history_rejected(self):
        leak = replace(self.c, history_available_at=self.c.decision_at)
        p = Portfolio(self.config)
        with self.assertRaisesRegex(ValueError, "future history"):
            p.buy((leak,), (Recommendation(leak.key, 10, Decimal(0), "fixture"),), DAY)

    def test_seeded_random_reproducible(self):
        candidates = [candidate(str(i)) for i in range(5)]
        self.assertEqual(RandomPolicy(self.settings).recommend(candidates),
                         RandomPolicy(self.settings).recommend(candidates))

    def test_last_year_policy_uses_completed_past_input(self):
        c = replace(self.c, history_net_increment=80)
        result = LastYearSame(self.settings).recommend([c])
        self.assertEqual(result[0].key, c.key)
        self.assertEqual(result[0].desired_units, 20)
        self.assertFalse(hasattr(c, "addressable_units"))
        self.assertFalse(hasattr(c, "final_confirmed"))

    def test_policy_drawdown_and_no_prebuy_counterfactual(self):
        market = MarketDataset(
            dataset_id="fixture", currency="USD", service_start=self.c.key.service_date,
            service_end=self.c.key.service_date,
            candidates_by_day={DAY: (self.c,)}, outcomes={self.c.key: self.o},
            settlement_by_day={self.c.key.service_date: (self.o,)},
        )
        no_buy = summarize(run_policy(market,self.config,self.settings,"no_prebuy"),
                           self.config.budget.amount)
        self.assertEqual(no_buy["total_contribution"], "105.00")
        self.assertEqual(no_buy["incremental_profit"], "0.00")
        self.assertIsNone(no_buy["incremental_roi_on_cumulative_spend"])
        random = summarize(run_policy(market,self.config,self.settings,"random"),
                           self.config.budget.amount)
        self.assertEqual(random["baseline_commission"], no_buy["baseline_commission"])
        self.assertGreater(Decimal(random["max_realized_incremental_drawdown"]),0)
        self.assertLess(Decimal(random["total_contribution"]),Decimal(no_buy["total_contribution"]))

    def test_invalid_historical_lag_rejected(self):
        raw = self.settings.model_dump() | {"comparison_lag_days": 14}
        with self.assertRaises(ValidationError):
            BacktestSettings.model_validate(raw)
