"""Golden economics, exact feasibility and optimization oracle tests."""
from dataclasses import replace
from decimal import Decimal as D
from itertools import product
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from procure_iq.core.config import AppConfig, load_config
from procure_iq.opportunity.scoring import score_opportunity
from procure_iq.opportunity.settings import load_opportunity_settings
from procure_iq.optimize.budget_sweep import sweep, with_budget
from procure_iq.optimize.constraints import Candidate, audit, choices_for, make_choice
from procure_iq.optimize.cvar_milp import solve
from procure_iq.optimize.newsvendor import critical_ratio, normal_order
from procure_iq.optimize.price_ceiling import price_ceiling
from procure_iq.optimize.scenarios import Regime, cvar_loss, market_regimes, mean
from procure_iq.optimize.settings import OptimizerSettings, load_optimizer_settings
from procure_iq.pipelines.plan import build_options, validate_snapshot
from procure_iq.risk.stop_loss import stop_loss_report
from procure_iq.simulate.settings import load_backtest_settings
from tests.unit.test_opportunity import fixture

ROOT = Path(__file__).resolve().parents[2]


class OptimizerTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT/"configs/default.yaml")
        self.screen = load_opportunity_settings(ROOT/"configs/opportunity.yaml")
        self.econ = load_backtest_settings(ROOT/"configs/backtest.yaml")
        self.settings = load_optimizer_settings(ROOT/"configs/optimizer.yaml")
        self.regimes = market_regimes(self.screen, self.config.optimize.scenarios)

    def candidate(self, name="a", config=None, **overrides):
        o, f = fixture(name, **overrides)
        c = config or self.config
        return Candidate(o, score_opportunity(o, f, c, self.econ, self.screen)), f

    def options(self, name="a", config=None, **overrides):
        c, f = self.candidate(name, config, **overrides)
        return choices_for(c, self.regimes, self.econ, config or self.config, self.screen,
                           f.cancellation_share)

    def config_with(self, budget="5000", **changes):
        raw = with_budget(self.config, D(budget)).model_dump()
        raw["optimize"].update(changes.pop("optimize", {}))
        raw["risk"].update(changes)
        return AppConfig.model_validate(raw)

    def test_regime_counts_exact_2000(self):
        self.assertEqual(len(self.regimes), 9)
        self.assertEqual(sum(r.count for r in self.regimes), 2000)
        self.assertEqual([r.count for r in self.regimes], [80,240,80,240,720,240,80,240,80])

    def test_regime_nondivisible_count(self):
        r = market_regimes(self.screen, 2033)
        self.assertEqual(sum(x.count for x in r), 2033)
        self.assertTrue(all(x.count > 0 for x in r))
        self.assertEqual(r, market_regimes(self.screen, 2033))

    def test_too_few_scenarios_rejected(self):
        with self.assertRaisesRegex(ValueError, "too small"):
            market_regimes(self.screen, 2)

    def test_cvar_worst_partial_mass(self):
        regimes = (Regime(0,0,2), Regime(1,1,8), Regime(2,2,90))
        profits = (D(-100),D(-50),D(10))
        self.assertEqual(cvar_loss(profits, regimes, D(".95")), D(70))
        self.assertEqual(mean(profits, regimes), D(3))

    def test_cvar_nonnegative_loss(self):
        self.assertEqual(cvar_loss((D(1),)*9, self.regimes,D(".95")), D(0))

    def test_newsvendor_golden(self):
        self.assertAlmostEqual(float(critical_ratio(D(2500),D(3800))), .34210526)
        self.assertEqual(normal_order(D(2500),D(3800),40,12), 35)
        self.assertEqual(normal_order(D(2500),D(3800),40,12,D(2000)), 47)

    def test_no_more_than_high_addressable_or_capacity(self):
        options = self.options()
        self.assertTrue(options)
        self.assertEqual(options[0].units, 10)
        self.assertTrue(all(c.units <= 17 for c in options))
        self.assertEqual(len(set(x.units for x in options)), len(options))

    def test_capital_exact_and_min_lot(self):
        candidate, _ = self.candidate()
        choice = make_choice(candidate,10,self.regimes,self.econ)
        self.assertEqual(choice.capital,D("632.40"))
        self.assertGreater(choice.expected_profit,0)
        with self.assertRaises(ValueError):
            make_choice(candidate,9,self.regimes,self.econ)

    def test_empty_plan(self):
        result = solve([],self.config,self.settings,self.regimes)
        self.assertEqual(result.status,"no_qualified_options")
        self.assertEqual(result.metrics.capital,0)
        self.assertEqual(result.metrics.cvar,0)

    def test_budget_and_profile_rescore_not_reuse_minimum_lot_gate(self):
        pairs = [fixture()]
        small, _ = build_options(pairs, with_budget(self.config,D(100)), self.screen,
                                 self.econ,self.regimes)
        large, _ = build_options(pairs,self.config,self.screen,self.econ,self.regimes)
        self.assertFalse(small)
        self.assertTrue(large)

    def test_city_constraint_total_not_individual(self):
        config = self.config_with("3000")
        a, b = self.options("a",config,supplier="a")[0],self.options("b",config,supplier="b")[0]
        with self.assertRaisesRegex(ValueError,"concentration"):
            audit([a,b],config,self.settings,self.regimes)

    def test_supplier_constraint_shared_across_cities(self):
        config = self.config_with("4000")
        a,b = self.options("a",config,city="Delhi")[0],self.options("b",config,city="Mumbai")[0]
        with self.assertRaisesRegex(ValueError,"concentration"):
            audit([a,b],config,self.settings,self.regimes)

    def test_route_concentration_across_suppliers(self):
        config = self.config_with("4000")
        common = {"product_type":"flight","route":"Delhi-Mumbai","departure_hour":9,
                  "rate_plan":None,"city":"Delhi"}
        a = self.options("a",config,supplier="airline-a",**common)[0]
        b = self.options("b",config,supplier="airline-b",**common)[0]
        with self.assertRaisesRegex(ValueError,"concentration"):
            audit([a,b],config,self.settings,self.regimes)

    def test_duplicate_position_rejected(self):
        options = self.options()
        with self.assertRaisesRegex(ValueError,"duplicate"):
            audit(options[:2],self.config,self.settings,self.regimes)

    def test_max_positions_constraint(self):
        config = self.config_with(optimize={"max_active_positions":1})
        choices = [self.options("a",config)[0], self.options("b",config)[0]]
        with self.assertRaisesRegex(ValueError,"active"):
            audit(choices,config,self.settings,self.regimes)

    def test_explicit_cash_budget_limit(self):
        config = self.config_with("2000",optimize={"max_city_share":1})
        settings = self.settings.model_copy(update={"max_supplier_share":D(1)})
        a,b,c,d = [self.options(name,config,city=name,supplier=name)[0] for name in "abcd"]
        with self.assertRaisesRegex(ValueError,"capital"):
            audit([a,b,c,d],config,settings,self.regimes)

    def test_risk_cap_rejects_modeled_loss(self):
        config = self.config_with("5000",stop_loss_pct_of_budget=D(0))
        c = self.options("r",config)[0]
        profits = (D(-50),)*3 + (D(1000),)*6
        risky = replace(c,profits=profits,expected_profit=mean(profits,self.regimes))
        with self.assertRaisesRegex(ValueError,"CVaR"):
            audit([risky],config,self.settings,self.regimes)
        result = solve([risky],config,self.settings,self.regimes)
        self.assertEqual(result.choices,[])

    def test_risk_profile_changes_choice(self):
        cfg = self.config_with("5000",risk_aversion=0,stop_loss_pct_of_budget=D(100),
                               optimize={"max_active_positions":1})
        a,b = self.options("a",cfg)[0],self.options("b",cfg)[0]
        profits = (D(-500),)*3 + (D(2000),)*6
        risky = replace(b,profits=profits,expected_profit=mean(profits,self.regimes))
        relaxed = solve([a,risky],cfg,self.settings,self.regimes)
        strict = self.config_with("5000",risk_aversion=2,stop_loss_pct_of_budget=D(0),
                                  optimize={"max_active_positions":1})
        conservative = solve([a,risky],strict,self.settings,self.regimes)
        self.assertEqual(relaxed.choices,[risky])
        self.assertEqual(conservative.choices,[a])

    def test_milp_matches_bruteforce_small_problem(self):
        config = self.config_with("5000",optimize={"max_active_positions":2})
        groups = [self.options(name,config,city=name,supplier=name)[:3] for name in "abc"]
        feasible = []
        for row in product(*[[None,*group] for group in groups]):
            try:
                feasible.append(audit([c for c in row if c],config,self.settings,self.regimes).objective)
            except ValueError:
                pass
        result = solve([c for group in groups for c in group],config,self.settings,self.regimes)
        self.assertEqual(result.metrics.objective,max(feasible))
        self.assertGreaterEqual(result.metrics.objective,result.greedy.objective)

    def test_solver_no_incumbent_fallback(self):
        with patch("procure_iq.optimize.cvar_milp.milp",return_value=SimpleNamespace(status=1,x=None)):
            result = solve(self.options(), self.config,self.settings,self.regimes)
        self.assertTrue(result.status.startswith("greedy_fallback_"))
        self.assertEqual(result.greedy,result.metrics)

    def test_ceiling_recomputes_cost_and_roi(self):
        c = self.options()[0]
        ceiling = price_ceiling(c,self.config,self.screen,self.econ,self.regimes)
        self.assertIsNotNone(ceiling)
        self.assertGreaterEqual(ceiling,c.candidate.score.unit_cost)
        # At a cost above the ceiling the same quantity fails its expected contribution/ROI hurdle.
        from procure_iq.opportunity.scoring import scenario_profit
        from procure_iq.simulate.contracts import cents, decimal
        q = c.units
        s = c.candidate.score
        demand = (s.addressable_p10,s.addressable_p50,s.addressable_p90)
        sale = (s.sale_p10,s.sale_p50,s.sale_p90)
        def margin(cost):
            financed = cost+cents(cost*decimal(self.config.optimize.annual_cost_of_capital)*14/365)
            profits = tuple(scenario_profit(q,demand[r.demand_index],sale[r.price_index],financed,
                              D(0),decimal(self.econ.commission_rate),D(r.count)).incremental_profit
                            for r in self.regimes)
            return mean(profits,self.regimes)-max(self.screen.min_expected_incremental_profit,
                                                  self.screen.min_expected_incremental_roi*financed*q)
        self.assertGreaterEqual(margin(ceiling),0)
        self.assertLess(margin(ceiling+D(".01")),0)

    def test_snapshot_duplicate_rejected(self):
        with self.assertRaisesRegex(ValueError,"duplicate"):
            validate_snapshot([fixture(),fixture()],"USD")

    def test_stop_loss_report_not_live(self):
        report = stop_loss_report(self.config,D(10))
        self.assertTrue(report["within_modeled_limit"])
        self.assertFalse(report["live_stop_loss_enforced"])
        with self.assertRaises(ValueError):
            stop_loss_report(self.config,D(100001))

    def test_settings_reject_unordered_sweep_and_limits(self):
        with self.assertRaises(ValidationError):
            OptimizerSettings.model_validate(self.settings.model_dump()|{"budget_multipliers":(1,.5)})
        with self.assertRaises(ValidationError):
            OptimizerSettings.model_validate(self.settings.model_dump()|{"max_route_share":2})

    def test_sweep_budgets_and_finite_difference(self):
        settings = self.settings.model_copy(update={"budget_multipliers":(D(".5"),D(1),D(2))})
        def fake(config):
            return SimpleNamespace(metrics=SimpleNamespace(expected_profit=config.budget.amount/2))
        values = list(sweep(self.config,settings,fake))
        self.assertEqual([v[1].budget.amount for v in values],[D(500000),D(1000000),D(2000000)])
        self.assertEqual([v[3] for v in values],[None,D(".5"),D(".5")])
