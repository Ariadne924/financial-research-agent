# -*- coding: utf-8 -*-
"""财务计算模块：同比/环比、通胀调整、达预期判断。

纯计算，无 LLM 依赖，可离线复现。所有函数返回结构化结果，标注公式与标签
（事实/推论/观点），供溯源日志与报告使用。
"""

from typing import Dict, Optional

from agent.calc_tools import year_over_year_growth

Num = Optional[float]


def pct_change(curr: Num, prev: Num) -> Dict:
    """同比/环比增长率（%）。prev 为 0 或缺失时返回 None。"""
    formula = f"({curr} - {prev}) / |{prev}| * 100"
    if curr is None or prev is None or prev == 0:
        return {"value": None, "formula": formula, "label": "推论"}
    return {
        "value": year_over_year_growth(curr, prev) * 100,
        "formula": formula,
        "label": "推论",
    }


def inflation_adjusted_growth(nominal_pct: Num, cpi_pct: Num) -> Dict:
    """通胀调整后的实际增长（费雪近似）：实际 ≈ 名义 - CPI。"""
    formula = f"{nominal_pct} - {cpi_pct}"
    if nominal_pct is None or cpi_pct is None:
        return {"value": None, "formula": formula, "label": "推论"}
    return {"value": nominal_pct - cpi_pct, "formula": formula, "label": "推论"}


def beat_expectation(
    actual: Num,
    expected: Num,
    tolerance_pct: float = 5.0,
    actual_source: str = "",
    expected_source: str = "",
) -> Dict:
    """达预期判断：|偏差| <= tolerance% 符合预期；actual>expected 为超预期；否则低于预期。

    actual 与 expected 来自不同材料（财报=事实、市场预期=事实），
    比较本身属「推论」，故 label=推论。
    """
    formula = f"({actual} - {expected}) / |{expected}| * 100"
    if actual is None or expected is None or expected == 0:
        return {"verdict": "无法判断", "diff_pct": None, "formula": formula, "label": "推论"}
    diff = (actual - expected) / abs(expected) * 100
    if abs(diff) <= tolerance_pct:
        verdict = "符合预期"
    elif diff > 0:
        verdict = "超预期"
    else:
        verdict = "低于预期"
    return {
        "verdict": verdict,
        "diff_pct": diff,
        "formula": formula,
        "label": "推论",
        "actual": actual,
        "expected": expected,
        "actual_source": actual_source,
        "expected_source": expected_source,
    }


def calc_summary(fields: Dict, cpi_pct: Num = None, expected: Dict = None) -> Dict:
    """对头部财务字段批量计算：同比、通胀调整实际增长、达预期。"""
    out = {}
    for key in ("revenue", "net_profit_attr", "net_profit_deducted", "op_cash_flow"):
        f = fields.get(key)
        if not f or f.get("value") is None:
            continue
        item = {}
        yoy = pct_change(f.get("value"), f.get("prev"))
        item["yoy_pct"] = yoy["value"]
        item["yoy_formula"] = yoy["formula"]
        if cpi_pct is not None:
            real = inflation_adjusted_growth(yoy["value"], cpi_pct)
            item["real_growth_pct"] = real["value"]
            item["real_growth_formula"] = real["formula"]
        if expected and key in expected and expected[key] is not None:
            item["beat"] = beat_expectation(
                f.get("value"),
                expected[key],
                actual_source=f"年报 P{f.get('source_page')}",
                expected_source="市场一致预期",
            )
        out[key] = item
    return out
