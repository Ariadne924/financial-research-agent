"""Public-contract tests for structured DCF sensitivity analysis."""

import unittest

from agent.valuation.sensitivity import generate_dcf_sensitivity


class SensitivityTests(unittest.TestCase):
    def test_generates_report_ready_single_and_two_variable_outputs(self) -> None:
        result = generate_dcf_sensitivity(
            cash_flows=[100.0, 110.0],
            terminal_cash_flow=112.2,
            base_wacc=0.10,
            base_terminal_growth=0.02,
            cash=10.0,
            debt=20.0,
            shares=10.0,
        )

        self.assertEqual(len(result.wacc_sensitivity), 5)
        self.assertEqual(len(result.terminal_growth_sensitivity), 5)
        self.assertEqual(len(result.matrix.columns), 5)
        self.assertEqual(len(result.matrix.rows), 5)
        self.assertTrue(all(len(row.values) == 5 for row in result.matrix.rows))
        self.assertEqual(result.matrix.base_cell, {"row": 2, "column": 2})
        self.assertGreater(
            result.wacc_sensitivity[0].value_per_share,
            result.wacc_sensitivity[-1].value_per_share,
        )
        self.assertLess(
            result.terminal_growth_sensitivity[0].value_per_share,
            result.terminal_growth_sensitivity[-1].value_per_share,
        )


if __name__ == "__main__":
    unittest.main()
