import unittest

from agent.schemas import ToolCall
from agent.tool_registry import ToolRegistry, ToolSpec


def _structured_payload(original_label: str) -> dict:
    evidence = {
        "id": "E-REV",
        "source_id": "SRC-REPORT",
        "source": "annual-report.pdf",
        "locator": "p.8",
        "excerpt": f"{original_label}为100元",
        "original_label": original_label,
        "statement": "income_statement",
        "observation_period_end": "2025-12-31",
        "observation_period_type": "FY",
        "consolidation_scope": "consolidated",
        "source_value": "100",
        "currency": "CNY",
        "unit": "元",
    }
    fact = {
        "fact_id": "FACT-REV",
        "text": f"{original_label}为100元。",
        "evidence_ids": ["E-REV"],
        "evidence_label": "fact_source_reported",
        "original_label": original_label,
        "statement": "income_statement",
        "period_end": "2025-12-31",
        "period_type": "FY",
        "consolidation_scope": "consolidated",
        "value": "100",
        "currency": "CNY",
        "unit": "元",
    }
    return {"evidence": [evidence], "facts": [fact]}


class ToolRegistryOntologyTests(unittest.TestCase):
    def test_boundary_resolves_alias_but_preserves_disclosure_label(self):
        registry = ToolRegistry()
        registry.register(
            ToolSpec(name="read_metric", description="fixture"),
            lambda _arguments: _structured_payload("销售收入"),
        )

        result = registry.execute(ToolCall(step_id="S-1", tool="read_metric"))

        self.assertEqual(result.status, "success")
        self.assertEqual(result.evidence[0].metric_id, "income.revenue")
        self.assertEqual(result.facts[0].metric_id, "income.revenue")
        self.assertEqual(result.facts[0].original_label, "销售收入")

    def test_ambiguous_alias_is_rejected_instead_of_silently_merged(self):
        registry = ToolRegistry()
        registry.register(
            ToolSpec(name="read_metric", description="fixture"),
            lambda _arguments: _structured_payload("利润"),
        )

        result = registry.execute(ToolCall(step_id="S-1", tool="read_metric"))

        self.assertEqual(result.status, "rejected")
        self.assertIn("指标口径有歧义", result.error)
        self.assertIn("income.net_profit", result.error)

    def test_supplied_metric_id_cannot_override_disclosure_meaning(self):
        registry = ToolRegistry()
        payload = _structured_payload("销售收入")
        payload["evidence"][0]["metric_id"] = "income.net_profit"
        payload["facts"][0]["metric_id"] = "income.net_profit"
        registry.register(
            ToolSpec(name="read_metric", description="fixture"),
            lambda _arguments: payload,
        )

        result = registry.execute(ToolCall(step_id="S-1", tool="read_metric"))

        self.assertEqual(result.status, "rejected")
        self.assertIn("指标编号与原始披露名称不一致", result.error)


if __name__ == "__main__":
    unittest.main()
