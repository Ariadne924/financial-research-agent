"""Presentation read model for historical and forecast financial statements."""
from __future__ import annotations


def _ratio(numerator, denominator):
    if numerator is None or denominator in (None, 0):
        return None
    return numerator / denominator


def build_model_profile(payload: dict, scenario: str = "base") -> dict:
    """Combine actuals and one forecast scenario into a stable metric taxonomy."""
    periods = ["2024A", "2025A", "2026E", "2027E", "2028E"]
    records = {}
    for year in (2024, 2025):
        records[f"{year}A"] = payload["historicals"][f"FY{year}"]
    forecasts = payload["scenarios"][scenario]
    for year in (2026, 2027, 2028):
        records[f"{year}E"] = forecasts[f"FY{year}"]

    def row(label: str, section: str, field: str, transform=None) -> dict:
        values = {"指标": label}
        for period in periods:
            value = records[period].get(section, {}).get(field)
            values[period] = transform(value) if transform and value is not None else value
        return values

    cash_flow_rows = [
        row("经营活动现金流", "cash_flow", "cfo"),
        row("资本开支", "cash_flow", "capex"),
    ]
    free_cash_flow = {"指标": "自由现金流"}
    cash_conversion = {"指标": "现金实现比率"}
    interest_coverage = {"指标": "利息保障倍数"}
    for period in periods:
        record = records[period]
        cash = record.get("cash_flow", {})
        income = record.get("income_statement", {})
        cfo, capex = cash.get("cfo"), cash.get("capex")
        free_cash_flow[period] = None if cfo is None or capex is None else cfo - capex
        cash_conversion[period] = _ratio(cfo, income.get("net_income"))
        operating_profit = None
        if income.get("gross_profit") is not None and income.get("opex") is not None:
            operating_profit = income["gross_profit"] - income["opex"]
        elif income.get("revenue") is not None and income.get("cogs") is not None:
            operating_profit = income["revenue"] - income["cogs"] - income.get("opex", 0)
        interest_coverage[period] = _ratio(operating_profit, income.get("interest"))
    cash_flow_rows.append(free_cash_flow)

    return {
        "scenario": scenario,
        "periods": periods,
        "sections": {
            "利润表": [
                row("营业收入", "income_statement", "revenue"),
                row("净利润", "income_statement", "net_income"),
            ],
            "资产负债表": [
                row("现金", "balance_sheet", "cash"),
                row("有息债务", "balance_sheet", "debt"),
            ],
            "现金流量表": cash_flow_rows,
            "盈利质量": [cash_conversion, interest_coverage],
        },
    }
