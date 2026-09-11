"""Deterministic, side-effect-free financial calculation primitives.

All rates returned by this module use decimal form: ``0.25`` means 25%.
LLMs may select these functions and explain their outputs, but must not perform
the arithmetic that is persisted in an agent result.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal


def _growth_rate(current: float, previous: float) -> float:
    if previous == 0:
        raise ValueError("previous must be non-zero")
    return (current - previous) / abs(previous)


def year_over_year_growth(current: float, previous_year: float) -> float:
    """Return year-over-year growth as a decimal rate.

    >>> year_over_year_growth(125.0, 100.0)
    0.25
    """
    return _growth_rate(current, previous_year)


def forecast_error_rate(forecast: Decimal, actual: Decimal) -> Decimal:
    """Return signed forecast error relative to the absolute actual value.

    Both inputs and the result use the same decimal-safe unit basis. A result
    of ``Decimal("0.2")`` means the forecast was 20% above the actual value.

    >>> forecast_error_rate(Decimal("120"), Decimal("100"))
    Decimal('0.2')
    """
    if actual == 0:
        raise ValueError("actual must be non-zero")
    return (forecast - actual) / abs(actual)


def quarter_over_quarter_growth(current: float, previous_quarter: float) -> float:
    """Return quarter-over-quarter growth as a decimal rate.

    >>> quarter_over_quarter_growth(90.0, 100.0)
    -0.1
    """
    return _growth_rate(current, previous_quarter)


def financial_ratio(
    numerator: float, denominator: float, denominator_name: str = "denominator"
) -> float:
    """Return a generic financial ratio after checking its denominator.

    >>> financial_ratio(12.0, 100.0, "revenue")
    0.12
    """
    if denominator == 0:
        raise ValueError(f"{denominator_name} must be non-zero")
    return numerator / denominator


def gross_margin(revenue: float, cost_of_revenue: float) -> float:
    """Return gross profit divided by revenue as a decimal rate.

    >>> gross_margin(100.0, 60.0)
    0.4
    """
    return financial_ratio(revenue - cost_of_revenue, revenue, "revenue")


def operating_margin(operating_profit: float, revenue: float) -> float:
    """Return operating profit divided by revenue as a decimal rate.

    >>> operating_margin(15.0, 100.0)
    0.15
    """
    return financial_ratio(operating_profit, revenue, "revenue")


def net_margin(net_profit: float, revenue: float) -> float:
    """Return net profit divided by revenue as a decimal rate.

    >>> net_margin(8.0, 100.0)
    0.08
    """
    return financial_ratio(net_profit, revenue, "revenue")


def return_on_equity(net_profit: float, average_equity: float) -> float:
    """Return net profit divided by average shareholders' equity.

    >>> return_on_equity(8.0, 80.0)
    0.1
    """
    return financial_ratio(net_profit, average_equity, "average_equity")


def per_share_value(amount: float, shares: float) -> float:
    """Return an amount divided by the share count on a consistent scale.

    >>> per_share_value(8.0, 4.0)
    2.0
    """
    return financial_ratio(amount, shares, "shares")


def weighted_average_cost_of_capital(
    risk_free_rate: float,
    beta: float,
    equity_risk_premium: float,
    pre_tax_cost_of_debt: float,
    tax_rate: float,
    equity_weight: float,
    debt_weight: float,
) -> float:
    """Calculate WACC from CAPM equity cost and after-tax debt cost.

    Capital weights are normalized by their sum, so callers may pass either
    weights or market values.

    >>> weighted_average_cost_of_capital(0.03, 1.2, 0.05, 0.04, 0.25, 0.6, 0.4)
    0.066
    """
    if not 0 <= tax_rate <= 1:
        raise ValueError("tax_rate must be between 0 and 1")
    if equity_weight < 0 or debt_weight < 0:
        raise ValueError("capital weights must be non-negative")
    total_weight = equity_weight + debt_weight
    if total_weight == 0:
        raise ValueError("at least one capital weight must be positive")
    normalized_equity = equity_weight / total_weight
    normalized_debt = debt_weight / total_weight
    cost_of_equity = risk_free_rate + beta * equity_risk_premium
    after_tax_cost_of_debt = pre_tax_cost_of_debt * (1 - tax_rate)
    return normalized_equity * cost_of_equity + normalized_debt * after_tax_cost_of_debt


def present_value(cash_flow: float, discount_rate: float, period: int) -> float:
    """Discount one future cash flow from a positive integer period.

    >>> round(present_value(100.0, 0.10, 2), 6)
    82.644628
    """
    if discount_rate <= -1:
        raise ValueError("discount_rate must be greater than -1")
    if isinstance(period, bool) or not isinstance(period, int) or period < 1:
        raise ValueError("period must be a positive integer")
    return cash_flow / (1 + discount_rate) ** period


def discounted_cash_flow_present_value(cash_flows: Sequence[float], discount_rate: float) -> float:
    """Discount cash flows for periods 1 through N to present value.

    >>> round(discounted_cash_flow_present_value([100.0, 100.0], 0.10), 6)
    173.553719
    """
    return sum(
        present_value(cash_flow, discount_rate, period)
        for period, cash_flow in enumerate(cash_flows, start=1)
    )


def gordon_growth_terminal_value(
    final_cash_flow: float, discount_rate: float, perpetual_growth_rate: float
) -> float:
    """Return terminal value at the end of the final explicit period.

    >>> gordon_growth_terminal_value(100.0, 0.10, 0.0)
    1000.0
    """
    if discount_rate <= perpetual_growth_rate:
        raise ValueError("discount_rate must exceed perpetual_growth_rate")
    return final_cash_flow * (1 + perpetual_growth_rate) / (discount_rate - perpetual_growth_rate)


def capitalized_terminal_value(
    next_period_cash_flow: float,
    discount_rate: float,
    perpetual_growth_rate: float,
) -> float:
    """Capitalize an already grown next-period cash flow.

    >>> capitalized_terminal_value(102.0, 0.10, 0.02)
    1275.0
    """
    if discount_rate <= perpetual_growth_rate:
        raise ValueError("discount_rate must exceed perpetual_growth_rate")
    return next_period_cash_flow / (discount_rate - perpetual_growth_rate)


def sum_financial_values(values: Sequence[float]) -> float:
    """Return the additive bridge total for values on one unit basis.

    >>> sum_financial_values([10.0, 20.0, -5.0])
    25.0
    """
    return sum(values)


def grow_financial_value(value: float, growth_rate: float) -> float:
    """Apply one period of growth to a financial value.

    >>> grow_financial_value(100.0, 0.02)
    102.0
    """
    return value * (1 + growth_rate)


def equity_value_from_enterprise(enterprise_value: float, cash: float, debt: float) -> float:
    """Bridge enterprise value to common-equity value.

    >>> equity_value_from_enterprise(100.0, 10.0, 30.0)
    80.0
    """
    return enterprise_value + cash - debt


def apply_valuation_multiple(metric: float, multiple: float) -> float:
    """Apply a market multiple to a per-share or aggregate metric.

    >>> apply_valuation_multiple(2.0, 12.0)
    24.0
    """
    if multiple < 0:
        raise ValueError("multiple must be non-negative")
    return metric * multiple


def comparable_values_per_share(
    earnings: float, shares: float, multiples: Sequence[float]
) -> list[float]:
    """Return per-share values implied by a sequence of P/E multiples.

    >>> comparable_values_per_share(100.0, 10.0, [8.0, 10.0])
    [80.0, 100.0]
    """
    eps = per_share_value(earnings, shares)
    return [apply_valuation_multiple(eps, multiple) for multiple in multiples]


def valuation_range(values: Sequence[float]) -> list[float]:
    """Return the inclusive low/high range of a non-empty value sequence.

    >>> valuation_range([12.0, 8.0, 10.0])
    [8.0, 12.0]
    """
    if not values:
        raise ValueError("values must be non-empty")
    return [min(values), max(values)]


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
