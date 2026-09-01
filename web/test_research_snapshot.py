# -*- coding: utf-8 -*-
import json
import tempfile
import unittest
from pathlib import Path

from web.research_snapshot import SnapshotError, load_research_snapshot


class ResearchSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)
        (self.out / "consolidated.json").write_text(
            json.dumps(
                {
                    "run_id": "demo-run",
                    "generated_at": "2026-08-30T18:00:00",
                    "trace_path": "logs/trace_demo.jsonl",
                    "reports": [{"year": 2025, "headline_fields": {}, "segments": [], "calc": {}}],
                }
            ),
            encoding="utf-8",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_loads_complete_snapshot_through_one_interface(self):
        (self.out / "valuation.json").write_text(
            json.dumps(
                {
                    "schema_version": 2,
                    "verdict": "合理",
                    "market": {},
                    "history": [],
                    "scenarios": {},
                    "market_implied": {},
                }
            ),
            encoding="utf-8",
        )
        (self.out / "memo.md").write_text("# 买方投资备忘录", encoding="utf-8")
        (self.out / "dcf.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "method": "FCFF",
                    "status": "screen-grade",
                    "wacc": {},
                    "scenarios": {},
                    "sensitivity": {},
                    "source_ledger": [],
                }
            ),
            encoding="utf-8",
        )

        snapshot = load_research_snapshot(self.out)

        self.assertEqual(snapshot.latest_year, 2025)
        self.assertEqual(snapshot.run_id, "demo-run")
        self.assertEqual(snapshot.valuation["verdict"], "合理")
        self.assertEqual(snapshot.dcf["method"], "FCFF")
        self.assertTrue(snapshot.readiness.is_ready)

    def test_missing_optional_artifacts_degrade_without_hiding_financials(self):
        snapshot = load_research_snapshot(self.out)

        self.assertEqual(list(snapshot.reports), [2025])
        self.assertFalse(snapshot.readiness.is_ready)
        self.assertIn("估值结果", snapshot.readiness.missing)
        self.assertIn("DCF 估值", snapshot.readiness.missing)
        self.assertIn("投资备忘录", snapshot.readiness.missing)

    def test_invalid_core_artifact_has_actionable_error(self):
        (self.out / "consolidated.json").write_text("{broken", encoding="utf-8")

        with self.assertRaisesRegex(SnapshotError, "重新运行 python -m agent.pipeline"):
            load_research_snapshot(self.out)

    def test_invalid_optional_valuation_degrades_locally(self):
        (self.out / "valuation.json").write_text('{"schema_version": 2}', encoding="utf-8")

        snapshot = load_research_snapshot(self.out)

        self.assertIsNone(snapshot.valuation)
        self.assertIn("估值结果", snapshot.readiness.missing)

    def test_invalid_optional_dcf_degrades_locally(self):
        (self.out / "dcf.json").write_text(
            '{"schema_version": 1}', encoding="utf-8"
        )

        snapshot = load_research_snapshot(self.out)

        self.assertIsNone(snapshot.dcf)
        self.assertIn("DCF 估值", snapshot.readiness.missing)

    def test_rejects_future_snapshot_contract_version(self):
        core = json.loads((self.out / "consolidated.json").read_text(encoding="utf-8"))
        core["schema_version"] = 99
        (self.out / "consolidated.json").write_text(json.dumps(core), encoding="utf-8")

        with self.assertRaisesRegex(SnapshotError, "不支持.*schema_version=99"):
            load_research_snapshot(self.out)


if __name__ == "__main__":
    unittest.main()
