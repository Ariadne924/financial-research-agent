"""Public-contract tests for deterministic financial calculations."""

import unittest

from agent.calc_tools import (
    discounted_cash_flow_present_value,
    gross_margin,
    net_margin,
    operating_margin,
    per_share_value,
    present_value,
    quarter_over_quarter_growth,
    return_on_equity,
    weighted_average_cost_of_capital,
    year_over_year_growth,
)


class CalculationToolTests(unittest.TestCase):
    def test_growth_rates_use_the_same_deterministic_formula(self) -> None:
        self.assertAlmostEqual(year_over_year_growth(125.0, 100.0), 0.25)
        self.assertAlmostEqual(quarter_over_quarter_growth(90.0, 100.0), -0.10)

    def test_common_profitability_ratios_have_explicit_denominators(self) -> None:
        self.assertAlmostEqual(gross_margin(100.0, 60.0), 0.40)
        self.assertAlmostEqual(operating_margin(15.0, 100.0), 0.15)
        self.assertAlmostEqual(net_margin(8.0, 100.0), 0.08)
        self.assertAlmostEqual(return_on_equity(8.0, 80.0), 0.10)
        self.assertAlmostEqual(per_share_value(8.0, 4.0), 2.0)

    def test_wacc_combines_capm_equity_and_after_tax_debt_cost(self) -> None:
        value = weighted_average_cost_of_capital(
            risk_free_rate=0.03,
            beta=1.2,
            equity_risk_premium=0.05,
            pre_tax_cost_of_debt=0.04,
            tax_rate=0.25,
            equity_weight=0.60,
            debt_weight=0.40,
        )
        self.assertAlmostEqual(value, 0.066)

    def test_cash_flows_are_discounted_from_period_one(self) -> None:
        value = discounted_cash_flow_present_value([100.0, 100.0], 0.10)
        self.assertAlmostEqual(value, 173.55371900826447)
        self.assertAlmostEqual(present_value(100.0, 0.10, 2), 82.64462809917354)


if __name__ == "__main__":
    unittest.main()
