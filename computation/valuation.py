"""Company-fundamentals valuation; broker forecasts are optional comparators only."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from statistics import median

from config import settings
from financial_core.calculations import (
    financial_ratio,
    per_share_value,
    year_over_year_growth,
)

CONSOLIDATED = settings.OUTPUT_DIR / "consolidated.json"
SNAPSHOT_FILE = settings.DATA_DIR / "06_price_data" / "云南锗业_002428_汇总.xlsx"
FORECAST_FILE = settings.DATA_DIR / "机构盈利预测.json"
MODEL_FILE = settings.OUTPUT_DIR / "model_package" / "model_output.json"


def _field(report: dict, name: str) -> dict:
    value = report["headline_fields"][name]
    return {"value": value.get("value"), "page": value.get("source_page")}


def load_company_history(path: Path = CONSOLIDATED) -> list[dict]:
    """Load annual-report facts only and retain page provenance."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    history = []
    for report in sorted(payload["reports"], key=lambda item: item["year"]):
        fields = {
            name: _field(report, name)
            for name in (
                "revenue",
                "net_profit_attr",
                "net_profit_deducted",
                "op_cash_flow",
                "net_assets_attr",
                "basic_eps",
                "diluted_eps",
                "weighted_roe",
            )
        }
        industries = [
            item for item in report.get("gross_margins", []) if item["type"] == "industry"
        ]
        gross_profit = sum(
            (item.get("revenue") or 0) - (item.get("cost") or 0) for item in industries
        )
        report_name = f"01_annual_reports/云南锗业_{report['year']}年年度报告.pdf"
        history.append(
            {
                "year": report["year"],
                "report_path": report_name,
                "revenue": fields["revenue"]["value"],
                "gross_profit": gross_profit or None,
                "net_profit": fields["net_profit_attr"]["value"],
                "net_profit_deducted": fields["net_profit_deducted"]["value"],
                "op_cash_flow": fields["op_cash_flow"]["value"],
                "net_assets": fields["net_assets_attr"]["value"],
                "reported_basic_eps": fields["basic_eps"]["value"],
                "reported_diluted_eps": fields["diluted_eps"]["value"],
                "reported_weighted_roe_pct": fields["weighted_roe"]["value"],
                "evidence": {
                    "financial_summary": {"path": report_name, "page": fields["revenue"]["page"]},
                    "net_profit": {"path": report_name, "page": fields["net_profit_attr"]["page"]},
                    "gross_profit": {
                        "path": report_name,
                        "page": industries[0].get("source_page") if industries else None,
                    },
                },
            }
        )
    if not history:
        raise RuntimeError("没有可用于自主估值的年报事实。")
    return history


def load_market_snapshot() -> dict:
    import pandas as pd

    frame = pd.read_excel(SNAPSHOT_FILE, sheet_name="行情快照")
    values = dict(zip(frame["指标"], frame["数值"], strict=True))
    return {
        "source": "06_price_data/云南锗业_002428_汇总.xlsx",
        "as_of": str(values["最新交易日"]),
        "price": float(values["最新收盘价(元)"]),
        "shares_100m": float(values["总股本(亿股)"]),
        "market_cap_100m": float(values["总市值(亿元)"]),
        "pe_ttm": float(values["PE(TTM)"]),
        "pb": float(values["PB"]),
    }


def derive_history(history: Iterable[dict], current_shares_100m: float) -> list[dict]:
    """Calculate comparable metrics with explicit share-count approximation."""
    derived = []
    for item in history:
        revenue = item["revenue"] / 1e8
        profit = item["net_profit"] / 1e8
        assets = item["net_assets"] / 1e8
        gross = None if item["gross_profit"] is None else item["gross_profit"] / 1e8
        reported_eps = item["reported_basic_eps"]
        implied_shares = (
            financial_ratio(profit, reported_eps, "reported_eps")
            if reported_eps and abs(reported_eps) >= 0.01
            else None
        )
        derived.append(
            {
                **item,
                "revenue_100m": round(revenue, 4),
                "gross_profit_100m": None if gross is None else round(gross, 4),
                "net_profit_100m": round(profit, 4),
                "net_assets_100m": round(assets, 4),
                "calculated_eps": round(per_share_value(profit, current_shares_100m), 4),
                "reported_eps": reported_eps,
                "reported_diluted_eps": item["reported_diluted_eps"],
                "book_value_per_share": round(per_share_value(assets, current_shares_100m), 4),
                "gross_margin_pct": (
                    None
                    if gross is None
                    else round(financial_ratio(gross, revenue, "revenue") * 100, 2)
                ),
                "net_margin_pct": round(financial_ratio(profit, revenue, "revenue") * 100, 2),
                "roe_pct_calculated": round(financial_ratio(profit, assets, "net_assets") * 100, 2),
                "cash_conversion": (
                    None
                    if abs(profit) < 0.01
                    else round(
                        financial_ratio(
                            item["op_cash_flow"] / 1e8,
                            profit,
                            "net_profit",
                        ),
                        2,
                    )
                ),
                "implied_weighted_shares_100m": None
                if implied_shares is None
                else round(implied_shares, 3),
                "share_basis": "current_total_shares_proxy",
            }
        )
    return derived


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower, upper = int(position), min(int(position) + 1, len(ordered) - 1)
    return ordered[lower] * (1 - position + lower) + ordered[upper] * (position - lower)


def build_independent_assumptions(history: list[dict], market_history_months: int) -> dict:
    margins = [item["net_margin_pct"] for item in history]
    growth = [
        year_over_year_growth(history[i]["revenue_100m"], history[i - 1]["revenue_100m"])
        for i in range(1, len(history))
    ]
    profit_ratio = sum(item["net_profit_100m"] > 0 for item in history) / len(history)
    cash_ratio = sum(item["op_cash_flow"] > 0 for item in history) / len(history)
    base_growth = min(0.15, max(0.0, median(growth)))
    base_margin = max(0.01, median(margins) / 100)
    optimistic_margin = min(0.06, max(base_margin, _percentile(margins, 0.75) / 100))
    quality = profit_ratio * 0.6 + cash_ratio * 0.4
    pe_low = round(8 + 4 * quality)
    pe_high = round(pe_low + 5 + min(3, base_growth * 20))
    low_roe = history[-1]["roe_pct_calculated"] < 5
    sufficient = market_history_months >= 36
    return {
        "method": "historical_market_percentiles" if sufficient else "fundamental_quality_degraded",
        "uses_historical_market_percentiles": sufficient,
        "evidence_limit": "行情历史不足 36 个月，不能形成可靠 PE/PB 历史分位；采用财务质量保守降级规则。"
        if not sufficient
        else "行情历史足以计算估值分位。",
        "profitability_quality_score": round(quality, 2),
        "pe_range": [pe_low, pe_high],
        "pb_range": [0.8 if low_roe else 1.0, 1.4 if low_roe else 1.8],
        "growth_rates": [0.0, round(base_growth, 4), min(0.25, round(max(base_growth, 0.20), 4))],
        "net_margin_rates": [
            max(0.0, _percentile(margins, 0.25) / 100),
            base_margin,
            optimistic_margin,
        ],
        "classification": "assumption",
    }


def _scenarios(history: list[dict], market: dict, assumptions: dict) -> dict:
    latest = history[-1]
    names = ("conservative", "base", "optimistic")
    pe_low, pe_high = assumptions["pe_range"]
    pb_low, pb_high = assumptions["pb_range"]
    pes, pbs = (
        (pe_low, round((pe_low + pe_high) / 2, 1), pe_high),
        (pb_low, round((pb_low + pb_high) / 2, 2), pb_high),
    )
    output = {}
    for index, name in enumerate(names):
        revenue = latest["revenue_100m"] * (1 + assumptions["growth_rates"][index])
        profit = revenue * assumptions["net_margin_rates"][index]
        eps = profit / market["shares_100m"]
        pe_value, pb_value = eps * pes[index], latest["book_value_per_share"] * pbs[index]
        pe_weight = 0.3 if latest["roe_pct_calculated"] < 5 else 0.6
        output[name] = {
            "revenue_100m": round(revenue, 2),
            "net_margin_pct": round(assumptions["net_margin_rates"][index] * 100, 2),
            "net_profit_100m": round(profit, 2),
            "eps": round(eps, 3),
            "pe_multiple": pes[index],
            "pb_multiple": pbs[index],
            "pe_value_per_share": round(pe_value, 2),
            "pb_value_per_share": round(pb_value, 2),
            "blended_value_per_share": round(pe_value * pe_weight + pb_value * (1 - pe_weight), 2),
            "classification": "formula",
        }
    return output


def _broker_comparison(path: Path | None, market: dict) -> dict:
    if path is None or not Path(path).is_file():
        return {"status": "unavailable", "role": "optional_cross_check", "rows": []}
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = []
    for broker in payload.get("brokers", []):
        for year, forecast in (broker.get("forecast") or {}).items():
            eps = forecast.get("eps")
            rows.append(
                {
                    "broker": broker["name"],
                    "year": year,
                    "forecast_net_profit_100m": forecast.get("np_100m"),
                    "forecast_eps": eps,
                    "price_implied_pe": None if not eps else round(market["price"] / eps, 1),
                }
            )
    return {"status": "available", "role": "optional_cross_check", "rows": rows}


def run_valuation(forecast_file: Path | None = FORECAST_FILE, write_output: bool = True) -> dict:
    market = load_market_snapshot()
    history = derive_history(load_company_history(), market["shares_100m"])
    assumptions = build_independent_assumptions(history, market_history_months=14)
    scenarios = _scenarios(history, market, assumptions)
    required_profit = market["market_cap_100m"] / assumptions["pe_range"][1]
    latest = history[-1]
    model_context = None
    if MODEL_FILE.is_file():
        model_payload = json.loads(MODEL_FILE.read_text(encoding="utf-8"))
        base_2028 = model_payload.get("scenarios", {}).get("base", {}).get("FY2028", {})
        model_context = {
            "status": model_payload.get("manifest", {}).get("status"),
            "period": "FY2028",
            "revenue_100m": base_2028.get("income_statement", {}).get("revenue"),
            "net_income_100m": base_2028.get("income_statement", {}).get("net_income"),
            "eps": base_2028.get("income_statement", {}).get("eps"),
            "role": "screening_cross_check",
        }
    evidence = {}
    for item in history:
        evidence[f"annual_{item['year']}_summary"] = {
            "path": item["report_path"],
            "page": item["evidence"]["financial_summary"]["page"],
            "title": f"{item['year']} 年报主要财务数据",
        }
        evidence[f"annual_{item['year']}_gross"] = {
            "path": item["report_path"],
            "page": item["evidence"]["gross_profit"]["page"],
            "title": f"{item['year']} 年报分行业毛利",
        }
    result = {
        "schema_version": 2,
        "valuation_basis": "company_fundamentals",
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "market": market,
        "history": history,
        "independent_assumptions": assumptions,
        "three_statement_model": model_context,
        "target_price_status": "withheld_screen_grade"
        if model_context and model_context["status"] != "decision-grade"
        else "diagnostic_range",
        "scenarios": scenarios,
        "fair_value_range": [
            scenarios["conservative"]["blended_value_per_share"],
            scenarios["optimistic"]["blended_value_per_share"],
        ],
        "market_implied": {
            "required_net_profit_100m": round(required_profit, 2),
            "required_eps": round(required_profit / market["shares_100m"], 2),
            "required_net_margin_pct_on_latest_revenue": round(
                required_profit / latest["revenue_100m"] * 100, 1
            ),
            "profit_multiple_vs_latest": round(
                required_profit / max(latest["net_profit_100m"], 0.01), 1
            ),
            "classification": "formula",
        },
        "broker_comparison": _broker_comparison(forecast_file, market),
        "evidence": evidence,
        "claims": [
            {
                "id": "independent_valuation_conclusion",
                "text": "现价远高于仅由五年公开财报和保守质量规则支持的自主估值区间，市场在交易尚未进入年报历史的盈利跃迁。",
                "kind": "opinion",
                "evidence_ids": ["annual_2021_summary", "annual_2025_summary", "annual_2025_gross"],
                "monitoring": "归母净利、扣非净利、经营现金流、ROE、化合物半导体毛利率",
            }
        ],
        "assumptions": [
            {"label": "事实", "assumption": "2021–2025 年报财务事实", "source": "公司年度报告"},
            {
                "label": "假设",
                "assumption": f"PE {assumptions['pe_range'][0]}–{assumptions['pe_range'][1]}x",
                "source": assumptions["evidence_limit"],
            },
            {
                "label": "假设",
                "assumption": f"PB {assumptions['pb_range'][0]}–{assumptions['pb_range'][1]}x",
                "source": "低 ROE、盈利与现金流稳定性调整",
            },
        ],
        "risks": [
            "五年盈利波动且两年扣非亏损，正常化盈利置信度有限。",
            "行情历史仅约 14 个月，未使用伪造的长期 PE/PB 分位。",
            "当前股本用于历史每股指标复算；若历史股本变化，应以报告期加权股本替换。",
        ],
    }
    low, high = result["fair_value_range"]
    result["verdict"] = (
        f"自主估值（不使用券商预测作主输入）为 {low:.2f}–{high:.2f} 元/股；现价 {market['price']:.2f} 元要求在 {assumptions['pe_range'][1]}x PE 下实现约 {required_profit:.2f} 亿元归母净利。该差距属于市场对未来盈利跃迁的定价，而非历史财报已验证事实。"
    )
    result["forward_pe"] = {}
    for row in result["broker_comparison"]["rows"]:
        view = result["forward_pe"].setdefault(row["broker"], {"name": row["broker"], "years": {}})
        view["years"][row["year"]] = row["price_implied_pe"]
    result["tp_scenario"] = {
        "valuation_range": result["fair_value_range"],
        "current_implied_pe_on_2028": None,
    }
    result["sensitivity"] = {
        "ge_labels": ["保守", "基准", "乐观"],
        "inp_labels": ["自主情景"],
        "matrix": [[scenarios[name]["net_profit_100m"]] for name in scenarios],
    }
    if write_output:
        settings.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        (settings.OUTPUT_DIR / "valuation.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return result


if __name__ == "__main__":
    print(json.dumps(run_valuation(), ensure_ascii=False, indent=2)[:4000])
