"""Public-contract tests for precision-aware numeric matching."""

import unittest

from agent.numeric_match import NumericMatchStatus, match_numeric


class NumericMatchTests(unittest.TestCase):
    def test_equivalent_chinese_magnitudes_match(self) -> None:
        result = match_numeric("12300万", "1.23亿")
        self.assertTrue(result.matched)
        self.assertEqual(result.status, NumericMatchStatus.MATCH)

    def test_comparison_uses_the_coarser_reported_precision(self) -> None:
        result = match_numeric("12.349亿", "12.3亿")
        self.assertTrue(result.matched)
        self.assertEqual(str(result.comparison_precision), "1E+7")

    def test_currency_mismatch_is_reported_separately(self) -> None:
        result = match_numeric("1.23亿美元", "1.23亿元")
        self.assertFalse(result.matched)
        self.assertEqual(result.status, NumericMatchStatus.UNIT_MISMATCH)

    def test_magnitude_mismatch_is_not_hidden_as_value_mismatch(self) -> None:
        result = match_numeric("12.3元", "12.3亿元")
        self.assertFalse(result.matched)
        self.assertEqual(result.status, NumericMatchStatus.UNIT_MISMATCH)

    def test_genuine_value_difference_is_rejected(self) -> None:
        result = match_numeric("1.24亿元", "1.23亿元")
        self.assertFalse(result.matched)
        self.assertEqual(result.status, NumericMatchStatus.VALUE_MISMATCH)

    def test_wrong_chinese_magnitude_is_reported_as_unit_error(self) -> None:
        result = match_numeric("12.3亿", "12.3万")
        self.assertFalse(result.matched)
        self.assertEqual(result.status, NumericMatchStatus.UNIT_MISMATCH)

    def test_commas_and_explicit_cny_do_not_change_the_value(self) -> None:
        self.assertTrue(match_numeric("人民币12,300万元", "1.23亿元").matched)


if __name__ == "__main__":
    unittest.main()
