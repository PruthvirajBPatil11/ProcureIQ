"""Full approved-plan -> settle -> expire -> feedback -> next plan scenario."""
import unittest
from .performance_fixture import run_experiment


class FeedbackPipelineTests(unittest.TestCase):
    def test_real_solver_approval_and_settled_cohorts(self):
        evidence=run_experiment(weeks=10)
        self.assertEqual(evidence["initial_eligible_lots"],0)
        self.assertGreater(evidence["adjusted_purchased_lots"],0)
        self.assertGreater(evidence["learning"]["adjusted_cohorts"],0)
        self.assertGreater(evidence["shadow"]["evaluated_lots"],0)
        self.assertLess(evidence["final_metrics"]["realized_net_paise"],0)
        self.assertEqual(evidence["ledger_verification"]["status"],"verified")
        self.assertEqual(evidence["final_metrics"]["realized_net_paise"],evidence["final_metrics"]["settled_contribution_paise"]-evidence["final_metrics"]["expired_cost_paise"])
        for cycle in evidence["cycles"]:
            if cycle["positions"]: self.assertLessEqual(cycle["cvar_paise"],cycle["risk_limit_paise"])
        self.assertFalse(evidence["execution_authorized"])
