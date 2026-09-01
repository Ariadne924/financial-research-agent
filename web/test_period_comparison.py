import unittest

from web.period_comparison import comparable_key, compare_snapshots, parse_period


class PeriodComparisonTests(unittest.TestCase):
    def test_period_parser_keeps_like_for_like_buckets(self):
        self.assertEqual(parse_period("云南锗业_2026年一季度报告.pdf").key, "2026Q1")
        self.assertEqual(parse_period("云南锗业_2026年半年度公告.pdf").key, "2026H1")
        self.assertEqual(comparable_key("2026H1"), "2025H1")

    def test_comparison_rejects_mixed_period_types(self):
        with self.assertRaises(ValueError):
            compare_snapshots({"period": "2026Q1", "fields": {}}, {"period": "2025H1", "fields": {}})


if __name__ == "__main__":
    unittest.main()
