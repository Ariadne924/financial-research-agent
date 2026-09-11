"""Compatibility adapter for the canonical deterministic calculation module.

New code should import :mod:`financial_core.calculations`. This adapter keeps
the original competition-facing ``agent.calc_tools`` interface stable while
existing integrations migrate.
"""

from financial_core.calculations import (
    apply_valuation_multiple,
    capitalized_terminal_value,
    comparable_values_per_share,
    discounted_cash_flow_present_value,
    equity_value_from_enterprise,
    financial_ratio,
    forecast_error_rate,
    gordon_growth_terminal_value,
    gross_margin,
    grow_financial_value,
    net_margin,
    operating_margin,
    per_share_value,
    present_value,
    quarter_over_quarter_growth,
    return_on_equity,
    sum_financial_values,
    valuation_range,
    weighted_average_cost_of_capital,
    year_over_year_growth,
)

__all__ = [
    "apply_valuation_multiple",
    "capitalized_terminal_value",
    "comparable_values_per_share",
    "discounted_cash_flow_present_value",
    "equity_value_from_enterprise",
    "financial_ratio",
    "forecast_error_rate",
    "gordon_growth_terminal_value",
    "gross_margin",
    "grow_financial_value",
    "net_margin",
    "operating_margin",
    "per_share_value",
    "present_value",
    "quarter_over_quarter_growth",
    "return_on_equity",
    "sum_financial_values",
    "valuation_range",
    "weighted_average_cost_of_capital",
    "year_over_year_growth",
]
