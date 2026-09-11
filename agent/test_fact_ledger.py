"""Behavior tests for the append-only verified fact ledger seam."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from agent.fact_ledger import FactConflictError, FactLedger, FactRecord


class FactLedgerTests(unittest.TestCase):
    def test_confirmed_fact_is_immutable_and_survives_reload(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "facts.jsonl"
            ledger = FactLedger(path)
            fact = FactRecord(
                fact_id="FACT-2025-REVENUE",
                text="云南锗业2025年度营业收入为人民币7.67亿元。",
                evidence_ids=("EV-ANNUAL-2025-P108-R1",),
                evidence_label="fact_source_reported",
                entity_id="SZSE-002428",
                metric_id="income.revenue",
                original_label="营业收入",
                period_end="2025-12-31",
                period_type="FY",
                consolidation_scope="consolidated",
                value="767000000",
                currency="CNY",
                unit="yuan",
            )

            ledger.append(fact)
            ledger.append(fact)

            reloaded = FactLedger(path)
            self.assertEqual(reloaded.get(fact.fact_id), fact)
            self.assertEqual(reloaded.all(), (fact,))
            with self.assertRaises(ValidationError):
                fact.text = "被模型改写的事实"

    def test_same_id_with_changed_content_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            ledger = FactLedger(Path(directory) / "facts.jsonl")
            original = FactRecord(
                fact_id="FACT-NET-PROFIT",
                text="归属于上市公司股东的净利润为2014.6万元。",
                evidence_ids=("EV-PROFIT",),
                evidence_label="fact_source_reported",
            )
            rewritten = original.model_copy(update={"text": "公司净利润为2014.6万元。"})

            ledger.append(original)

            with self.assertRaisesRegex(FactConflictError, "FACT-NET-PROFIT"):
                ledger.append(rewritten)

    def test_fact_without_evidence_cannot_enter_ledger(self) -> None:
        with self.assertRaises(ValidationError):
            FactRecord(
                fact_id="FACT-UNSUPPORTED",
                text="没有来源的事实。",
                evidence_ids=(),
                evidence_label="fact_source_reported",
            )

    def test_revision_preserves_history_and_resolves_the_value_known_as_of_date(self) -> None:
        ledger = FactLedger()
        original = FactRecord(
            fact_id="FACT-2025-REVENUE-ORIGINAL",
            text="云南锗业2025年度营业收入为人民币7.67亿元。",
            evidence_ids=("EV-2025-ANNUAL-108",),
            evidence_label="fact_source_reported",
            entity_id="SZSE-002428",
            metric_id="income.revenue",
            original_label="营业收入",
            period_end="2025-12-31",
            period_type="FY",
            consolidation_scope="consolidated",
            value="767000000",
            currency="CNY",
            unit="yuan",
            disclosed_at="2026-03-20",
        )
        corrected = original.model_copy(
            update={
                "fact_id": "FACT-2025-REVENUE-CORRECTED",
                "text": "云南锗业2025年度营业收入更正为人民币7.72亿元。",
                "value": "772000000",
                "evidence_ids": ("EV-2025-CORRECTION-01",),
                "disclosed_at": "2026-04-15",
                "supersedes_fact_id": original.fact_id,
                "revision_reason": "更正公告",
            }
        )

        ledger.append(original)
        ledger.append(corrected)

        self.assertEqual(
            ledger.active_as_of(
                "2026-03-31",
                entity_id="SZSE-002428",
                metric_id="income.revenue",
                period_end="2025-12-31",
                consolidation_scope="consolidated",
            ),
            (original,),
        )
        self.assertEqual(
            ledger.active_as_of(
                "2026-04-30",
                entity_id="SZSE-002428",
                metric_id="income.revenue",
                period_end="2025-12-31",
                consolidation_scope="consolidated",
            ),
            (corrected,),
        )
        self.assertEqual(
            ledger.history(
                entity_id="SZSE-002428",
                metric_id="income.revenue",
                period_end="2025-12-31",
                consolidation_scope="consolidated",
            ),
            (original, corrected),
        )

    def test_revision_cannot_silently_change_the_financial_coordinate(self) -> None:
        ledger = FactLedger()
        original = FactRecord(
            fact_id="FACT-2025-REVENUE",
            text="云南锗业2025年度营业收入为人民币7.67亿元。",
            evidence_ids=("EV-REVENUE",),
            evidence_label="fact_source_reported",
            entity_id="SZSE-002428",
            metric_id="income.revenue",
            original_label="营业收入",
            period_end="2025-12-31",
            period_type="FY",
            consolidation_scope="consolidated",
            value="767000000",
            currency="CNY",
            unit="yuan",
            disclosed_at="2026-03-20",
        )
        ledger.append(original)
        invalid_revision = original.model_copy(
            update={
                "fact_id": "FACT-2024-REVENUE",
                "period_end": "2024-12-31",
                "evidence_ids": ("EV-OTHER",),
                "disclosed_at": "2026-04-15",
                "supersedes_fact_id": original.fact_id,
            }
        )

        with self.assertRaisesRegex(FactConflictError, "财务坐标"):
            ledger.append(invalid_revision)

    def test_historical_view_excludes_facts_without_a_disclosure_date(self) -> None:
        ledger = FactLedger()
        undated = FactRecord(
            fact_id="FACT-UNDATED",
            text="该事实缺少披露日期。",
            evidence_ids=("EV-UNDATED",),
            evidence_label="fact_source_reported",
        )
        ledger.append(undated)

        self.assertEqual(ledger.active_as_of("2025-12-31"), ())


if __name__ == "__main__":
    unittest.main()
