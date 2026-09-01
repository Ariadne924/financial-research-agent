"""Report-ready deterministic DCF sensitivity analysis."""

from __future__ import annotations

from pydantic import BaseModel, Field

from agent.calc_tools import (
    capitalized_terminal_value,
    discounted_cash_flow_present_value,
    equity_value_from_enterprise,
    per_share_value,
    present_value,
    sum_financial_values,
)


class SensitivityPoint(BaseModel):
    """One parameter value and its implied per-share valuation."""

    parameter_value: float
    value_per_share: float | None


class SensitivityMatrixRow(BaseModel):
    """One WACC row across terminal-growth columns."""

    wacc: float
    values: list[float | None] = Field(min_length=5)


class SensitivityMatrix(BaseModel):
    """Tabular WACC by terminal-growth output for report rendering."""

    columns: list[float] = Field(min_length=5)
    rows: list[SensitivityMatrixRow] = Field(min_length=5)
    base_cell: dict[str, int]


class DcfSensitivityResult(BaseModel):
    """Single- and two-variable sensitivity results."""

    wacc_sensitivity: list[SensitivityPoint] = Field(min_length=5)
    terminal_growth_sensitivity: list[SensitivityPoint] = Field(min_length=5)
    matrix: SensitivityMatrix
    terminal_cash_flow_held_constant: float | None


def _value_per_share(
    *,
    cash_flows: list[float],
    terminal_cash_flow: float | None,
    wacc: float,
    terminal_growth: float,
    cash: float,
    debt: float,
    shares: float,
) -> float | None:
    if terminal_cash_flow is None or wacc <= terminal_growth:
        return None
    explicit_value = discounted_cash_flow_present_value(cash_flows, wacc)
    terminal_value = capitalized_terminal_value(
        terminal_cash_flow,
        wacc,
        terminal_growth,
    )
    discounted_terminal = present_value(
        terminal_value,
        wacc,
        len(cash_flows),
    )
    enterprise_value = sum_financial_values(
        [explicit_value, discounted_terminal]
    )
    equity_value = equity_value_from_enterprise(
        enterprise_value,
        cash,
        debt,
    )
    return per_share_value(equity_value, shares)


def generate_dcf_sensitivity(
    *,
    cash_flows: list[float],
    terminal_cash_flow: float | None,
    base_wacc: float,
    base_terminal_growth: float,
    cash: float,
    debt: float,
    shares: float,
) -> DcfSensitivityResult:
    """Generate WACC, growth, and 5×5 DCF sensitivity outputs.

    ``terminal_cash_flow`` is the already grown first cash flow after the
    explicit forecast. Every result is calculated by :mod:`agent.calc_tools`.
    """
    if not cash_flows:
        raise ValueError("cash_flows must be non-empty")
    if shares <= 0:
        raise ValueError("shares must be positive")
    wacc_values = [
        base_wacc + offset for offset in (-0.02, -0.01, 0.0, 0.01, 0.02)
    ]
    growth_values = [
        base_terminal_growth + offset
        for offset in (-0.01, -0.005, 0.0, 0.005, 0.01)
    ]

    def calculate(wacc: float, growth: float) -> float | None:
        return _value_per_share(
            cash_flows=cash_flows,
            terminal_cash_flow=terminal_cash_flow,
            wacc=wacc,
            terminal_growth=growth,
            cash=cash,
            debt=debt,
            shares=shares,
        )

    wacc_sensitivity = [
        SensitivityPoint(
            parameter_value=wacc,
            value_per_share=calculate(wacc, base_terminal_growth),
        )
        for wacc in wacc_values
    ]
    growth_sensitivity = [
        SensitivityPoint(
            parameter_value=growth,
            value_per_share=calculate(base_wacc, growth),
        )
        for growth in growth_values
    ]
    rows = [
        SensitivityMatrixRow(
            wacc=wacc,
            values=[calculate(wacc, growth) for growth in growth_values],
        )
        for wacc in wacc_values
    ]
    return DcfSensitivityResult(
        wacc_sensitivity=wacc_sensitivity,
        terminal_growth_sensitivity=growth_sensitivity,
        matrix=SensitivityMatrix(
            columns=growth_values,
            rows=rows,
            base_cell={"row": 2, "column": 2},
        ),
        terminal_cash_flow_held_constant=terminal_cash_flow,
    )
