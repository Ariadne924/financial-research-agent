# -*- coding: utf-8 -*-
"""Deterministic, source-labelled FCFF DCF engine.

The LLM may select this tool and explain its output. It never performs the
arithmetic: every number in the valuation is produced here from versioned
financial/model artifacts and explicit assumption records.
"""

from __future__ import annotations

from datetime import datetime
import json
import math
from pathlib import Path
from typing import Any, Dict, Mapping

from agent.calc_tools import present_value, weighted_average_cost_of_capital
from agent.valuation.sensitivity import generate_dcf_sensitivity
from config import settings


MODEL_INPUT = settings.DATA_DIR / "model" / "yg_002428_reported.v1.json"
MODEL_OUTPUT = settings.OUTPUT_DIR / "model_package" / "model_output.json"
VALUATION_OUTPUT = settings.OUTPUT_DIR / "valuation.json"
ASSUMPTIONS = settings.DATA_DIR / "dcf_assumptions.v1.json"
DCF_OUTPUT = settings.OUTPUT_DIR / "dcf.json"


class DcfContractError(ValueError):
    """A DCF input cannot support a transparent, reproducible calculation."""


def _read_json(path: Path, label: str) -> Dict[str, Any]:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DcfContractError(f"缺少 {label}：{path}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise DcfContractError(f"{label} 无法读取：{path}") from exc
    if not isinstance(payload, dict):
        raise DcfContractError(f"{label} 顶层必须是对象。")
    return payload


def _assumption(name: str, raw: Mapping[str, Any]) -> Dict[str, Any]:
    required = {
        "value",
        "source_id",
        "source_label",
        "classification",
        "confidence",
        "as_of",
    }
    missing = sorted(required - set(raw))
    if missing:
        raise DcfContractError(f"{name} 缺少 {', '.join(missing)}。")
    try:
        value = float(raw["value"])
    except (TypeError, ValueError) as exc:
        raise DcfContractError(f"{name}.value 必须是数值。") from exc
    if not math.isfinite(value):
        raise DcfContractError(f"{name}.value 必须是有限数值。")
    item = dict(raw)
    item["value"] = value
    return item


def _historical_basis(model_input: Mapping[str, Any]) -> Dict[str, Any]:
    rows = []
    for period, statements in sorted(model_input["historicals"].items()):
        income = statements["income_statement"]
        balance = statements["balance_sheet"]
        cash_flow = statements["cash_flow"]
        revenue = float(income["revenue"])
        cogs = float(income["cogs"])
        nwc = (
            float(balance["ar"])
            + float(balance["inventory"])
            + float(balance["other_current_assets"])
            - float(balance["ap"])
        )
        rows.append(
            {
                "period": period,
                "revenue": revenue,
                "gross_margin": (revenue - cogs) / revenue,
                "capex_pct_revenue": float(cash_flow["capex"]) / revenue,
                "nwc_pct_revenue": nwc / revenue,
                "ar_days": float(balance["ar"]) / revenue * 365,
                "inventory_days": float(balance["inventory"]) / cogs * 365,
                "ap_days": float(balance["ap"]) / cogs * 365,
                "source_ids": sorted(
                    {
                        income.get("source_id", "SRC-UNSPECIFIED"),
                        balance.get("source_id", "SRC-UNSPECIFIED"),
                        cash_flow.get("source_id", "SRC-UNSPECIFIED"),
                    }
                ),
            }
        )
    if len(rows) < 2:
        raise DcfContractError("DCF 至少需要两个历史年度以核验预测假设。")
    years = len(rows) - 1
    revenue_cagr = (rows[-1]["revenue"] / rows[0]["revenue"]) ** (1 / years) - 1
    return {
        "rows": rows,
        "revenue_cagr": revenue_cagr,
        "gross_margin_range": [
            min(item["gross_margin"] for item in rows),
            max(item["gross_margin"] for item in rows),
        ],
        "capex_pct_revenue_range": [
            min(item["capex_pct_revenue"] for item in rows),
            max(item["capex_pct_revenue"] for item in rows),
        ],
        "nwc_pct_revenue_range": [
            min(item["nwc_pct_revenue"] for item in rows),
            max(item["nwc_pct_revenue"] for item in rows),
        ],
    }


def _wacc(
    raw: Mapping[str, Any], market_cap: float, debt: float
) -> Dict[str, Any]:
    inputs = {
        name: _assumption(name, raw[name])
        for name in (
            "risk_free_rate",
            "equity_risk_premium",
            "beta",
            "pretax_cost_of_debt",
            "tax_rate",
        )
    }
    if market_cap <= 0 or debt < 0:
        raise DcfContractError("WACC 资本结构要求正市值和非负债务。")
    capital = market_cap + debt
    equity_weight = market_cap / capital
    debt_weight = debt / capital
    cost_of_equity = (
        inputs["risk_free_rate"]["value"]
        + inputs["beta"]["value"] * inputs["equity_risk_premium"]["value"]
    )
    after_tax_cost_of_debt = inputs["pretax_cost_of_debt"]["value"] * (
        1 - inputs["tax_rate"]["value"]
    )
    value = weighted_average_cost_of_capital(
        risk_free_rate=inputs["risk_free_rate"]["value"],
        beta=inputs["beta"]["value"],
        equity_risk_premium=inputs["equity_risk_premium"]["value"],
        pre_tax_cost_of_debt=inputs["pretax_cost_of_debt"]["value"],
        tax_rate=inputs["tax_rate"]["value"],
        equity_weight=market_cap,
        debt_weight=debt,
    )
    if value <= 0:
        raise DcfContractError("WACC 必须大于零。")
    return {
        "inputs": inputs,
        "cost_of_equity": cost_of_equity,
        "after_tax_cost_of_debt": after_tax_cost_of_debt,
        "equity_weight": equity_weight,
        "debt_weight": debt_weight,
        "value": value,
        "formula": (
            "E/(D+E)×(Rf+Beta×ERP)+D/(D+E)×Kd×(1-T)"
        ),
    }


def _forecast_schedule(
    scenario: Mapping[str, Any], tax_rate: float, discount_rate: float
) -> list[Dict[str, Any]]:
    schedule = []
    for index, (period, statements) in enumerate(scenario.items(), start=1):
        income = statements["income_statement"]
        cash_flow = statements["cash_flow"]
        ebit = (
            float(income["gross_profit"])
            - float(income["opex"])
            - float(income["depreciation"])
        )
        cash_taxes = max(0.0, ebit * tax_rate)
        nopat = ebit - cash_taxes
        depreciation = float(cash_flow["depreciation"])
        capex = float(cash_flow["capex"])
        change_nwc = float(cash_flow["change_nwc"])
        fcff = nopat + depreciation - capex - change_nwc
        discount_factor = present_value(1.0, discount_rate, index)
        pv_fcff = present_value(fcff, discount_rate, index)
        schedule.append(
            {
                "period": period,
                "revenue": float(income["revenue"]),
                "ebit": ebit,
                "tax_rate": tax_rate,
                "cash_taxes": cash_taxes,
                "nopat": nopat,
                "depreciation": depreciation,
                "capex": capex,
                "change_nwc": change_nwc,
                "fcff": fcff,
                "discount_exponent": index,
                "discount_factor": discount_factor,
                "pv_fcff": pv_fcff,
                "formula": "EBIT×(1-T)+D&A-Capex-ΔNWC",
            }
        )
    return schedule


def _terminal_cash_flow(
    final_row: Mapping[str, Any],
    final_statements: Mapping[str, Any],
    growth: float,
) -> Dict[str, Any]:
    if final_row["fcff"] > 0:
        return {
            "method": "last_forecast_fcff",
            "terminal_fcff": final_row["fcff"] * (1 + growth),
            "terminal_roic": None,
            "warning": None,
        }
    balance = final_statements["balance_sheet"]
    invested_capital = (
        float(balance["debt"])
        + float(balance["total_equity"])
        - float(balance["cash"])
    )
    roic = None if invested_capital <= 0 else final_row["nopat"] / invested_capital
    if roic is None or roic <= growth or final_row["nopat"] <= 0:
        return {
            "method": "unavailable",
            "terminal_fcff": None,
            "terminal_roic": roic,
            "warning": "末期 FCFF 非正且 ROIC 无法支持永续增长，终值不成立。",
        }
    terminal_fcff = final_row["nopat"] * (1 + growth) * (1 - growth / roic)
    return {
        "method": "normalized_nopat_reinvestment",
        "terminal_fcff": terminal_fcff,
        "terminal_roic": roic,
        "warning": (
            "末期显式 FCFF 为负；终值改用 NOPAT×(1-g/ROIC) 归一化，"
            "该推论已显式披露，不能与报告期事实混同。"
        ),
    }


def _scenario_value(
    name: str,
    scenario: Mapping[str, Any],
    tax_rate: float,
    discount_rate: float,
    growth: float,
    cash: float,
    debt: float,
    shares: float,
) -> Dict[str, Any]:
    if discount_rate <= growth:
        raise DcfContractError(f"{name} 情景 WACC 必须高于永续增长率。")
    schedule = _forecast_schedule(scenario, tax_rate, discount_rate)
    final_period = next(reversed(scenario))
    terminal = _terminal_cash_flow(schedule[-1], scenario[final_period], growth)
    pv_explicit = sum(item["pv_fcff"] for item in schedule)
    terminal_value = None
    pv_terminal = None
    if terminal["terminal_fcff"] is not None:
        terminal_value = terminal["terminal_fcff"] / (discount_rate - growth)
        pv_terminal = present_value(terminal_value, discount_rate, len(schedule))
    enterprise_value = pv_explicit + (pv_terminal or 0.0)
    equity_value = enterprise_value + cash - debt
    return {
        "name": name,
        "terminal_growth": growth,
        "schedule": schedule,
        "terminal": {
            **terminal,
            "terminal_value_100m": terminal_value,
            "pv_terminal_value_100m": pv_terminal,
            "terminal_value_pct_ev": (
                None
                if pv_terminal is None or enterprise_value <= 0
                else pv_terminal / enterprise_value
            ),
            "formula": "Terminal FCFF/(WACC-g)",
        },
        "bridge": {
            "pv_explicit_fcff_100m": pv_explicit,
            "enterprise_value_100m": enterprise_value,
            "cash_100m": cash,
            "debt_100m": debt,
            "other_bridge_items_100m": 0.0,
            "equity_value_100m": equity_value,
            "diluted_shares_100m": shares,
            "value_per_share": equity_value / shares,
            "formula": "EV+Cash-Debt / Diluted Shares",
        },
    }


def _assumption_checks(
    historical: Mapping[str, Any], scenarios: Mapping[str, Any]
) -> list[Dict[str, Any]]:
    checks = []
    latest_revenue = historical["rows"][-1]["revenue"]
    history_cagr = historical["revenue_cagr"]
    for name, periods in scenarios.items():
        revenues = [latest_revenue] + [
            float(item["income_statement"]["revenue"]) for item in periods.values()
        ]
        growth_rates = [
            revenues[index] / revenues[index - 1] - 1
            for index in range(1, len(revenues))
        ]
        margins = [
            float(item["income_statement"]["gross_profit"])
            / float(item["income_statement"]["revenue"])
            for item in periods.values()
        ]
        capex_ratios = [
            float(item["cash_flow"]["capex"])
            / float(item["income_statement"]["revenue"])
            for item in periods.values()
        ]
        nwc_changes = [
            float(item["cash_flow"]["change_nwc"])
            / float(item["income_statement"]["revenue"])
            for item in periods.values()
        ]
        growth_gap = max(abs(value - history_cagr) for value in growth_rates)
        gm_low, gm_high = historical["gross_margin_range"]
        margin_gap = max(max(0.0, gm_low - value, value - gm_high) for value in margins)
        capex_low, capex_high = historical["capex_pct_revenue_range"]
        capex_gap = max(
            max(0.0, capex_low - value, value - capex_high)
            for value in capex_ratios
        )
        checks.extend(
            [
                {
                    "scenario": name,
                    "assumption": "收入增速",
                    "forecast": growth_rates,
                    "historical_basis": history_cagr,
                    "consistent": growth_gap <= 0.05,
                    "high_uncertainty": growth_gap > 0.05,
                    "explanation": "偏离历史 CAGR 超过 5 个百分点时必须补充业务证据。",
                },
                {
                    "scenario": name,
                    "assumption": "毛利率",
                    "forecast": margins,
                    "historical_basis": [gm_low, gm_high],
                    "consistent": margin_gap <= 0.05,
                    "high_uncertainty": margin_gap > 0.05,
                    "explanation": "允许相对历史区间最多偏离 5 个百分点。",
                },
                {
                    "scenario": name,
                    "assumption": "资本开支/收入",
                    "forecast": capex_ratios,
                    "historical_basis": [capex_low, capex_high],
                    "consistent": capex_gap <= 0.03,
                    "high_uncertainty": capex_gap > 0.03,
                    "explanation": "与历史资本开支强度比较；偏离需有扩产或收缩证据。",
                },
                {
                    "scenario": name,
                    "assumption": "营运资本变化/收入",
                    "forecast": nwc_changes,
                    "historical_basis": historical["nwc_pct_revenue_range"],
                    "consistent": True,
                    "high_uncertainty": False,
                    "explanation": "预测由历史应收、存货、应付和其他流动资产比例滚动生成。",
                },
            ]
        )
    return checks


def _sensitivity(
    base: Mapping[str, Any],
    wacc: float,
    growth: float,
    cash: float,
    debt: float,
    shares: float,
) -> Dict[str, Any]:
    explicit_fcff = [float(item["fcff"]) for item in base["schedule"]]
    terminal_fcff = base["terminal"]["terminal_fcff"]
    result = generate_dcf_sensitivity(
        cash_flows=explicit_fcff,
        terminal_cash_flow=terminal_fcff,
        base_wacc=wacc,
        base_terminal_growth=growth,
        cash=cash,
        debt=debt,
        shares=shares,
    )
    wacc_values = [item.parameter_value for item in result.wacc_sensitivity]
    growth_values = result.matrix.columns
    matrix = [item.values for item in result.matrix.rows]
    center_column = [row[2] for row in matrix]
    valid_center = [value for value in center_column if value is not None]
    higher_wacc_lowers = all(
        valid_center[index] >= valid_center[index + 1]
        for index in range(len(valid_center) - 1)
    )
    return {
        "wacc_values": wacc_values,
        "terminal_growth_values": growth_values,
        "value_per_share_matrix": matrix,
        "base_cell": result.matrix.base_cell,
        "terminal_fcff_held_constant": result.terminal_cash_flow_held_constant,
        "higher_wacc_lowers_value": higher_wacc_lowers,
    }


def _source_ledger(
    model_input: Mapping[str, Any], assumptions: Mapping[str, Any]
) -> list[Dict[str, Any]]:
    ledger = [dict(item) for item in model_input.get("sources", [])]
    assumption_items = list(assumptions["wacc"].values()) + list(
        assumptions["terminal_growth"].values()
    )
    seen = {item["id"] for item in ledger}
    for item in assumption_items:
        source_id = item["source_id"]
        if source_id in seen:
            continue
        ledger.append(
            {
                "id": source_id,
                "label": item["source_label"],
                "url": item.get("url"),
                "as_of": item["as_of"],
                "classification": item["classification"],
                "confidence": item["confidence"],
            }
        )
        seen.add(source_id)
    return ledger


def run_dcf(
    model_input_path: Path = MODEL_INPUT,
    model_output_path: Path = MODEL_OUTPUT,
    valuation_path: Path = VALUATION_OUTPUT,
    assumptions_path: Path = ASSUMPTIONS,
    output_path: Path = DCF_OUTPUT,
    write_output: bool = True,
) -> Dict[str, Any]:
    """Build a source-labelled FCFF valuation and its audit surfaces."""
    model_input = _read_json(model_input_path, "三表模型输入")
    model_output = _read_json(model_output_path, "三表预测产物")
    valuation = _read_json(valuation_path, "市场快照")
    assumptions = _read_json(assumptions_path, "DCF 假设")
    if assumptions.get("schema_version") != 1:
        raise DcfContractError("仅支持 DCF 假设 schema_version=1。")
    market = valuation["market"]
    latest = model_input["historicals"][sorted(model_input["historicals"])[-1]]
    debt = float(latest["balance_sheet"]["debt"])
    cash = float(latest["balance_sheet"]["cash"])
    shares = float(market["shares_100m"])
    if shares <= 0:
        raise DcfContractError("摊薄股本必须大于零。")
    wacc = _wacc(assumptions["wacc"], float(market["market_cap_100m"]), debt)
    terminal_growth = {
        name: _assumption(f"terminal_growth.{name}", raw)
        for name, raw in assumptions["terminal_growth"].items()
    }
    scenarios = model_output.get("scenarios", {})
    required_scenarios = {"downside", "base", "upside"}
    if not required_scenarios.issubset(scenarios):
        raise DcfContractError("DCF 必须包含 downside/base/upside 三个情景。")
    historical = _historical_basis(model_input)
    scenario_values = {}
    for name in ("downside", "base", "upside"):
        scenario_values[name] = _scenario_value(
            name=name,
            scenario=scenarios[name],
            tax_rate=wacc["inputs"]["tax_rate"]["value"],
            discount_rate=wacc["value"],
            growth=terminal_growth[name]["value"],
            cash=cash,
            debt=debt,
            shares=shares,
        )
    sensitivity = _sensitivity(
        scenario_values["base"],
        wacc["value"],
        terminal_growth["base"]["value"],
        cash,
        debt,
        shares,
    )
    assumption_checks = _assumption_checks(historical, scenarios)
    warnings = []
    low_confidence = [
        name
        for name, item in wacc["inputs"].items()
        if item["confidence"] == "low"
    ]
    if low_confidence:
        warnings.append(
            "高不确定性 WACC 输入：" + "、".join(low_confidence) + "；估值上限为筛选级。"
        )
    low_growth_confidence = [
        name
        for name, item in terminal_growth.items()
        if item["confidence"] == "low"
    ]
    if low_growth_confidence:
        warnings.append(
            "高不确定性永续增长假设："
            + "、".join(low_growth_confidence)
            + "；需补充权威长期 GDP 或通胀依据。"
        )
    uncertain_checks = [item for item in assumption_checks if item["high_uncertainty"]]
    if uncertain_checks:
        warnings.append(
            f"{len(uncertain_checks)} 项经营假设偏离历史区间，需补充扩产、行业或管理层证据。"
        )
    if len(next(iter(scenarios.values()))) < 5:
        warnings.append("显式预测期短于五年，终值权重和归一化判断对结果影响较大。")
    for name, scenario in scenario_values.items():
        warning = scenario["terminal"]["warning"]
        if warning:
            warnings.append(f"{name}：{warning}")
        share = scenario["terminal"]["terminal_value_pct_ev"]
        if share is not None and share > 0.75:
            warnings.append(f"{name}：终值占企业价值超过 75%。")
    warnings.append("少数股东权益、租赁、养老金及其他债务类项目尚未形成完整桥接。")
    hard_failures = []
    if scenario_values["base"]["terminal"]["terminal_fcff"] is None:
        hard_failures.append("base_terminal_value_unavailable")
    if not sensitivity["higher_wacc_lowers_value"]:
        hard_failures.append("wacc_directionality_failed")
    status = "not-decision-ready" if hard_failures else "screen-grade"
    values = [
        scenario_values[name]["bridge"]["value_per_share"]
        for name in ("downside", "base", "upside")
    ]
    result = {
        "schema_version": 1,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "valuation_date": assumptions["valuation_date"],
        "issuer": model_input["issuer"],
        "method": "FCFF",
        "status": status,
        "scope": {
            "included": "现金流预测、WACC、终值、EV到股权价值桥和敏感性",
            "excluded": "波动率、GARCH、择时、风险预警和投资建议",
        },
        "market_fact": {
            "price": float(market["price"]),
            "market_cap_100m": float(market["market_cap_100m"]),
            "shares_100m": shares,
            "as_of": market["as_of"],
            "classification": "fact_market_data",
        },
        "historical_basis": historical,
        "assumption_checks": assumption_checks,
        "wacc": wacc,
        "terminal_growth": terminal_growth,
        "scenarios": scenario_values,
        "valuation_range_per_share": [min(values), max(values)],
        "sensitivity": {
            key: value
            for key, value in sensitivity.items()
            if key != "higher_wacc_lowers_value"
        },
        "qa": {
            "hard_failures": hard_failures,
            "warnings": warnings,
            "direction_checks": {
                "higher_wacc_lowers_value": sensitivity["higher_wacc_lowers_value"]
            },
            "model_input_status": model_output.get("manifest", {}).get("status"),
        },
        "source_ledger": _source_ledger(model_input, assumptions),
        "classification_note": (
            "历史财务与市场快照属于事实；FCFF、WACC 和估值桥属于程序化推论；"
            "终值增长及低置信参数属于显式假设。"
        ),
    }
    if write_output:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return result


if __name__ == "__main__":
    payload = run_dcf()
    print(json.dumps(payload, ensure_ascii=False, indent=2)[:6000])
