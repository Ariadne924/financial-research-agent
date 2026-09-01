"""Deterministic Chain-of-Verification checks for valuation logic."""

from __future__ import annotations

from collections.abc import Sequence

from agent.agent_protocol import SelfVerificationItem


def verify_dcf_logic(
    *,
    wacc: float,
    industry_wacc_range: tuple[float, float],
    terminal_growth: float,
    long_term_gdp_growth: float,
    projected_working_capital_days: float | None = None,
    historical_working_capital_days: Sequence[float] | None = None,
) -> list[SelfVerificationItem]:
    """Check DCF assumption reasonableness without repeating arithmetic.

    Returns two mandatory checks (WACC and perpetual growth) and an optional
    working-capital consistency check when both historical and projected days
    are supplied.
    """
    low_wacc, high_wacc = industry_wacc_range
    wacc_passed = low_wacc <= wacc <= high_wacc
    checks = [
        SelfVerificationItem(
            question="WACC 是否落在已披露的行业合理区间？",
            passed=wacc_passed,
            reasoning=(
                f"WACC={wacc:.2%}，行业依据区间为 "
                f"{low_wacc:.2%}–{high_wacc:.2%}。"
            ),
        ),
        SelfVerificationItem(
            question="永续增长率是否未超过长期 GDP 增速依据？",
            passed=terminal_growth <= long_term_gdp_growth,
            reasoning=(
                f"永续增长率={terminal_growth:.2%}，长期 GDP 增速上限="
                f"{long_term_gdp_growth:.2%}。"
            ),
        ),
    ]
    if (
        projected_working_capital_days is not None
        and historical_working_capital_days
    ):
        historical_low = min(historical_working_capital_days)
        historical_high = max(historical_working_capital_days)
        checks.append(
            SelfVerificationItem(
                question="营运资本假设是否与历史周转天数区间一致？",
                passed=(
                    historical_low
                    <= projected_working_capital_days
                    <= historical_high
                ),
                reasoning=(
                    f"预测周转天数={projected_working_capital_days:.1f}，"
                    f"历史区间={historical_low:.1f}–{historical_high:.1f}。"
                ),
            )
        )
    return checks


def verify_comparable_logic(
    *,
    net_profit: float,
    pe_multiples: Sequence[float],
    industry_pe_range: tuple[float, float],
) -> list[SelfVerificationItem]:
    """Check whether a P/E method and its peer multiples are defensible."""
    low_pe, high_pe = industry_pe_range
    multiples_in_range = all(low_pe <= value <= high_pe for value in pe_multiples)
    return [
        SelfVerificationItem(
            question="盈利为正且适合使用 P/E 方法吗？",
            passed=net_profit > 0,
            reasoning=f"用于估值的归母净利润={net_profit:g}。",
        ),
        SelfVerificationItem(
            question="所选 P/E 倍数是否落在已披露行业区间？",
            passed=multiples_in_range,
            reasoning=(
                f"采用倍数={list(pe_multiples)}，行业依据区间="
                f"{low_pe:g}–{high_pe:g} 倍。"
            ),
        ),
        SelfVerificationItem(
            question="可比倍数样本是否至少覆盖三个观测值？",
            passed=len(pe_multiples) >= 3,
            reasoning=f"当前可比倍数观测数={len(pe_multiples)}。",
        ),
    ]
