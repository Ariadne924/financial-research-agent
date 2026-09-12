import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from tools.corpus_registry import CorpusRegistry


class CorpusRegistryTests(unittest.TestCase):
    def test_registered_company_resolves_by_name_code_ticker_and_alias(self) -> None:
        registry = CorpusRegistry.model_validate(
            {
                "schema_version": 1,
                "issuers": [
                    {
                        "entity_id": "SZSE-000001",
                        "name": "平安银行",
                        "ticker": "000001.SZ",
                        "aliases": ["平银"],
                        "role": "research_target",
                    }
                ],
            }
        )

        for reference in ("平安银行", "平银", "000001", "000001.SZ", "SZSE-000001"):
            with self.subTest(reference=reference):
                issuer = registry.resolve(reference)
                self.assertIsNotNone(issuer)
                self.assertEqual(issuer.entity_id, "SZSE-000001")

        matched = registry.match_text("请分析000001最新一季的现金流")
        self.assertIsNotNone(matched)
        self.assertEqual(matched.name, "平安银行")

    def test_registry_loads_from_a_versioned_data_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "corpus_registry.v1.json"
            path.write_text(
                '{"schema_version":1,"issuers":[{"entity_id":"SSE-600000",'
                '"name":"浦发银行","ticker":"600000.SH","aliases":[],'
                '"role":"research_target"}]}',
                encoding="utf-8",
            )

            registry = CorpusRegistry.load(path)

        self.assertEqual(registry.require("600000").name, "浦发银行")

    def test_ambiguous_aliases_are_rejected_at_the_configuration_seam(self) -> None:
        with self.assertRaises(ValidationError):
            CorpusRegistry.model_validate(
                {
                    "schema_version": 1,
                    "issuers": [
                        {
                            "entity_id": "SZSE-000001",
                            "name": "甲公司",
                            "ticker": "000001.SZ",
                            "aliases": ["共同简称"],
                            "role": "research_target",
                        },
                        {
                            "entity_id": "SSE-600000",
                            "name": "乙公司",
                            "ticker": "600000.SH",
                            "aliases": ["共同简称"],
                            "role": "comparable",
                        },
                    ],
                }
            )

    def test_multi_company_question_is_not_silently_collapsed_to_one_issuer(self) -> None:
        registry = CorpusRegistry.model_validate(
            {
                "schema_version": 1,
                "issuers": [
                    {
                        "entity_id": "SZSE-000001",
                        "name": "平安银行",
                        "ticker": "000001.SZ",
                        "aliases": [],
                        "role": "research_target",
                    },
                    {
                        "entity_id": "SSE-600000",
                        "name": "浦发银行",
                        "ticker": "600000.SH",
                        "aliases": [],
                        "role": "comparable",
                    },
                ],
            }
        )

        matches = registry.match_all("比较平安银行与浦发银行的经营现金流")

        self.assertEqual([item.entity_id for item in matches], ["SZSE-000001", "SSE-600000"])
        self.assertIsNone(registry.match_text("比较平安银行与浦发银行的经营现金流"))


if __name__ == "__main__":
    unittest.main()
