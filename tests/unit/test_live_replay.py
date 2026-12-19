from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from procure_iq.core.config import load_config
from procure_iq.features.contracts import LabelRow
from procure_iq.opportunity.contracts import ForecastPoint, ObservedOpportunity
from procure_iq.opportunity.settings import load_opportunity_settings
from procure_iq.optimize.budget_sweep import with_budget
from procure_iq.optimize.settings import load_optimizer_settings
from procure_iq.pipelines.replay import decisions_for
from procure_iq.risk.stop_loss import freeze_reasons
from procure_iq.simulate.replay import MaturityFeed, run_replay, utc
from procure_iq.simulate.replay_settings import ReplaySettings
from procure_iq.simulate.settings import load_backtest_settings
from tests.unit.test_opportunity import fixture

ROOT = Path(__file__).resolve().parents[2]
DAY = date(2026, 9, 30)


def point(pid, day, service, confirmed=40, city="Bengaluru", supplier="supplier"):
    lead = (service-day).days
    o, f = fixture(pid, row_id=f"{pid}:{service}:{lead}", observed_at=utc(day),
                   service_date=service, lead_days=lead, confirmed=confirmed,
                   remaining_capacity=100-confirmed, city=city, supplier=supplier)
    f = ForecastPoint.model_validate(f.model_dump() | {
        "demand_p10": min(D(30), D(o.remaining_capacity)),
        "demand_p50": min(D(40), D(o.remaining_capacity)),
        "demand_p90": min(D(50), D(o.remaining_capacity)),
    })
    return o, f


def outcome(o, net=50, quote=150):
    final = min(o.capacity, o.confirmed+net)
    return LabelRow(row_id=o.row_id, product_id=o.product_id, service_date=o.service_date,
                    observed_at=o.observed_at, label_available_at=utc(o.service_date), split="test",
                    remaining_net_confirmed=final-o.confirmed, future_accepted_bookings=final-o.confirmed,
                    future_cancellations=0, future_cancellation_share=0, final_confirmed=final,
                    final_market_quote=quote, future_weighted_market_quote=quote,
                    future_sold_out=final==o.capacity, final_sold_out=final==o.capacity)


class LiveReplayTests(unittest.TestCase):
    def setUp(self):
        self.config = with_budget(load_config(ROOT/"configs/default.yaml"), D(5000))
        self.screen = load_opportunity_settings(ROOT/"configs/opportunity.yaml")
        self.econ = load_backtest_settings(ROOT/"configs/backtest.yaml")
        self.opt = load_optimizer_settings(ROOT/"configs/optimizer.yaml")
        self.service = DAY+timedelta(days=14)
        self.a = point("a", DAY, self.service)
        self.a2 = point("a", DAY+timedelta(days=1), self.service, confirmed=42)
        self.b = point("b", DAY+timedelta(days=1), self.service+timedelta(days=1))
        self.c = point("c", self.service, self.service+timedelta(days=14),
                       city="Delhi", supplier="other")
        self.snapshots = {DAY:[self.a], DAY+timedelta(days=1):[self.a2,self.b], self.service:[self.c]}
        self.labels = {o.row_id:outcome(o) for pairs in self.snapshots.values() for o,_ in pairs}

    def replay(self, settings=None, **kwargs):
        return run_replay(self.snapshots, MaturityFeed(self.labels), self.config, self.screen,
                          self.econ, self.opt, settings or ReplaySettings(), **kwargs)

    def test_maturity_feed_rejects_early_and_late_outcomes(self):
        feed = MaturityFeed(self.labels)
        with self.assertRaises(ValueError):
            feed.settle(self.a[0].row_id, DAY)
        with self.assertRaises(ValueError):
            feed.settle(self.a[0].row_id, self.service+timedelta(days=1))
        self.assertEqual(feed.settle(self.a[0].row_id, self.service).service_date, self.service)

    def test_no_future_label_changes_purchase_before_maturity(self):
        baseline = self.replay(policy="greedy")
        self.labels[self.a[0].row_id] = outcome(self.a[0], net=0, quote=50)
        changed = self.replay(policy="greedy")
        def prefix(r):
            return [e for e in r.events if e["day"] < str(self.service)]
        self.assertEqual(prefix(baseline), prefix(changed))
        self.assertNotEqual(baseline.summary["incremental_profit"], changed.summary["incremental_profit"])

    def test_no_duplicate_product_service_purchase(self):
        r = self.replay()
        self.assertGreater(r.summary["purchases"], 0)
        self.assertEqual(len({(t["product_id"],t["service_date"]) for t in r.trades}),len(r.trades))

    def test_exact_cash_balance_and_exposures(self):
        r = self.replay()
        for x in r.daily:
            self.assertEqual(D(x["cash_available"])+D(x["capital_committed"]),
                             self.config.budget.amount+D(x["cumulative_cash_profit"]))
            self.assertLessEqual(D(x["max_city_exposure"]), D(1750))
            self.assertLessEqual(D(x["max_supplier_exposure"]), D(1250))
            self.assertGreaterEqual(D(x["cash_available"]),0)
            self.assertLessEqual(x["active_positions"],self.config.optimize.max_active_positions)
        self.assertEqual(D(r.summary["ending_cash"]), D(5000)+D(r.summary["cash_profit"]))
        self.assertEqual(r.daily[-1]["active_positions"],0)
        self.assertEqual(r.summary["units_purchased"],r.summary["units_sold"]+r.summary["units_unsold"])

    def test_explicit_stress_freezes_and_latches(self):
        stress = ReplaySettings(stress_start=DAY+timedelta(days=1),
                                stress_demand_multiplier=D(0),stress_price_multiplier=D(".5"))
        r = self.replay(stress)
        self.assertEqual(r.summary["freeze_day"],str(DAY+timedelta(days=1)))
        self.assertGreater(r.summary["frozen_days"],0)
        purchases=[e for e in r.events if e["type"]=="virtual_purchase"]
        self.assertTrue(purchases)
        self.assertTrue(all(e["day"]==str(DAY) for e in purchases))
        self.assertEqual(r.summary["units_sold"],0)
        self.assertEqual(r.summary["terminal_open_positions"],0)
        self.assertLess(D(r.summary["incremental_profit"]),-D(r.summary["stop_loss_target"]))
        self.assertTrue(all(x["buys"]==0 for x in r.daily if x["frozen"]))

    def test_stress_not_applied_before_onset(self):
        normal=self.replay()
        stress=self.replay(ReplaySettings(stress_start=DAY+timedelta(days=1),
                                          stress_demand_multiplier=D(0),stress_price_multiplier=D(".5")))
        self.assertEqual(normal.daily[0],stress.daily[0])

    def test_decision_limit_still_updates_held_checkpoint(self):
        r = self.replay(decision_end=DAY)
        self.assertEqual(r.summary["last_decision_cutoff"],str(DAY))
        self.assertTrue(all(e["day"]==str(DAY) for e in r.events if e["type"]=="virtual_purchase"))
        self.assertGreater(r.daily[1]["fresh_held_marks"],0)
        self.assertEqual(r.daily[1]["solver_status"],"monitor_only")

    def test_no_prebuy_baseline(self):
        r = self.replay(policy="no_prebuy")
        self.assertEqual(r.summary["purchases"],0)
        self.assertEqual(D(r.summary["incremental_profit"]),0)
        self.assertEqual(D(r.summary["ending_cash"]),D(5000))

    def test_replay_verifies_without_running_solver(self):
        r = self.replay()
        with patch("procure_iq.simulate.replay.allocate",side_effect=AssertionError("solver not allowed")):
            verified = self.replay(decisions=decisions_for(r))
        self.assertEqual(r,verified)

    def test_reject_tampered_buy_after_freeze(self):
        settings = ReplaySettings(stress_start=DAY+timedelta(days=1),stress_demand_multiplier=D(0))
        r = self.replay(settings)
        altered=decisions_for(r)
        altered[str(DAY+timedelta(days=1))]["buys"]=[{"row_id":self.b[0].row_id,"units":10}]
        with self.assertRaises(ValueError):
            self.replay(settings, decisions=altered)

    def test_reject_unqualified_tampered_lot(self):
        r = self.replay()
        altered=decisions_for(r)
        altered[str(DAY)]["buys"][0]["units"]=9999
        with self.assertRaises((KeyError, ValueError)):
            self.replay(decisions=altered)

    def test_losses_threshold_and_zero_policy(self):
        self.assertEqual(freeze_reasons(D(0),D(0),D(0)),())
        self.assertEqual(freeze_reasons(D(-500),D(0),D(500)),("realized_loss_limit",))
        self.assertEqual(freeze_reasons(D(0),D(500),D(500)),())
        self.assertEqual(freeze_reasons(D(0),D(501),D(500)),("projected_cvar_breach",))

    def test_invalid_stress_settings(self):
        with self.assertRaises(ValidationError):
            ReplaySettings(stress_demand_multiplier=D(".5"))
        with self.assertRaises(ValidationError):
            ReplaySettings(stress_start=DAY,stress_price_multiplier=D(0))

    def test_non_utc_cutoff_rejected(self):
        o,f=self.a
        invalid=ObservedOpportunity.model_validate(o.model_dump() | {
            "observed_at":o.observed_at+timedelta(hours=1)})
        self.snapshots[DAY]=[(invalid,f)]
        with self.assertRaises(ValueError):
            self.replay()
