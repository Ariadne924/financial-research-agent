"""Behavior tests for accounting-aware metric resolution."""

import unittest

from financial_core.metric_ontology import default_metric_ontology


class MetricOntologyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ontology = default_metric_ontology()

    def test_financial_synonym_resolves_to_stable_metric_id(self) -> None:
        result = self.ontology.resolve("公司本期销售收入是多少？")

        self.assertEqual(result.status, "resolved")
        self.assertEqual(result.metric_id, "income.revenue")
        self.assertEqual(result.matched_alias, "销售收入")

    def test_longest_alias_prevents_net_profit_scope_collapse(self) -> None:
        result = self.ontology.resolve("归母净利润同比增长多少？")

        self.assertEqual(result.status, "resolved")
        self.assertEqual(result.metric_id, "income.net_profit_attributable_parent")
        self.assertNotEqual(result.metric_id, "income.net_profit")

    def test_vague_profit_term_requires_disambiguation(self) -> None:
        result = self.ontology.resolve("公司的利润怎么样？")

        self.assertEqual(result.status, "ambiguous")
        self.assertIsNone(result.metric_id)
        self.assertIn("income.net_profit", result.candidate_metric_ids)
        self.assertIn("income.net_profit_attributable_parent", result.candidate_metric_ids)

    def test_related_cash_flow_metrics_are_not_treated_as_synonyms(self) -> None:
        operating = self.ontology.resolve("经营现金流是多少？")
        free = self.ontology.resolve("自由现金流是多少？")

        self.assertEqual(operating.metric_id, "cash_flow.net_cash_from_operations")
        self.assertEqual(free.metric_id, "cash_flow.free_cash_flow")
        self.assertNotEqual(operating.metric_id, free.metric_id)

    def test_main_business_revenue_is_not_collapsed_into_total_revenue(self) -> None:
        main_business = self.ontology.resolve("主营业务收入是多少？")
        total = self.ontology.resolve("营业收入是多少？")

        self.assertEqual(main_business.status, "resolved")
        self.assertEqual(main_business.metric_id, "income.main_business_revenue")
        self.assertEqual(total.metric_id, "income.revenue")
        self.assertNotEqual(main_business.metric_id, total.metric_id)


if __name__ == "__main__":
    unittest.main()
