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

    historicals = payload["historicals"]

    def previous_record(period: str) -> dict | None:
        year = int(period[:4])
        if period.endswith("A"):
            return historicals.get(f"FY{year - 1}")
        if year == 2026:
            return historicals.get("FY2025")
        return forecasts.get(f"FY{year - 1}")

    def operating_profit(record: dict) -> float | None:
        income = record.get("income_statement", {})
        if income.get("gross_profit") is not None and income.get("opex") is not None:
            return income["gross_profit"] - income["opex"]
        required = (income.get("revenue"), income.get("cogs"), income.get("opex"))
        if any(value is None for value in required):
            return None
        return required[0] - required[1] - required[2]

    def net_working_capital(record: dict) -> float | None:
        balance = record.get("balance_sheet", {})
        values = (
            balance.get("ar"),
            balance.get("inventory"),
            balance.get("other_current_assets"),
            balance.get("ap"),
        )
        if any(value is None for value in values):
            return None
        return values[0] + values[1] + values[2] - values[3]

    def capital_employed(record: dict) -> float | None:
        balance = record.get("balance_sheet", {})
        equity = balance.get("total_equity", balance.get("common_equity"))
        values = (balance.get("debt"), equity, balance.get("cash"))
        if any(value is None for value in values):
            return None
        return values[0] + values[1] - values[2]

    def row(label: str, section: str, field: str, transform=None) -> dict:
        values = {"指标": label}
        for period in periods:
            value = records[period].get(section, {}).get(field)
            values[period] = transform(value) if transform and value is not None else value
        return values

    derived: dict[str, dict[str, float | None]] = {}
    for period in periods:
        record = records[period]
        prior = previous_record(period)
        cash = record.get("cash_flow", {})
        income = record.get("income_statement", {})
        cfo, capex = cash.get("cfo"), cash.get("capex")
        gross_profit = income.get("gross_profit")
        if gross_profit is None and None not in (income.get("revenue"), income.get("cogs")):
            gross_profit = income["revenue"] - income["cogs"]
        profit = operating_profit(record)
        pretax_income = income.get("pretax_income")
        if pretax_income is None and None not in (income.get("net_income"), income.get("taxes")):
            pretax_income = income["net_income"] + income["taxes"]
        shares = income.get("shares")
        if shares is None and income.get("eps") not in (None, 0):
            shares = income.get("net_income") / income["eps"]
        current_ppe = record.get("balance_sheet", {}).get("ppe_net")
        prior_ppe = prior.get("balance_sheet", {}).get("ppe_net") if prior else None
        depreciation = cash.get("depreciation")
        if depreciation is None and None not in (prior_ppe, capex, current_ppe):
            depreciation = prior_ppe + capex - current_ppe
        current_nwc = net_working_capital(record)
        prior_nwc = net_working_capital(prior) if prior else None
        change_nwc = cash.get("change_nwc")
        if change_nwc is None and None not in (current_nwc, prior_nwc):
            change_nwc = current_nwc - prior_nwc
        balance = record.get("balance_sheet", {})
        net_debt = (
            None
            if balance.get("debt") is None or balance.get("cash") is None
            else balance["debt"] - balance["cash"]
        )
        prior_balance = prior.get("balance_sheet", {}) if prior else {}
        prior_net_debt = (
            None
            if prior_balance.get("debt") is None or prior_balance.get("cash") is None
            else prior_balance["debt"] - prior_balance["cash"]
        )
        current_capital = capital_employed(record)
        prior_capital = capital_employed(prior) if prior else None
        average_capital = (
            None
            if current_capital is None or prior_capital is None
            else (current_capital + prior_capital) / 2
        )
        current_equity = balance.get("total_equity", balance.get("common_equity"))
        prior_equity = prior_balance.get("total_equity", prior_balance.get("common_equity"))
        average_equity = (
            None
            if current_equity is None or prior_equity is None
            else (current_equity + prior_equity) / 2
        )
        other_adjustments = None
        if None not in (cfo, income.get("net_income"), depreciation, change_nwc):
            other_adjustments = cfo - income["net_income"] - depreciation + change_nwc
        total_equity_and_liabilities = None
        if None not in (balance.get("total_liabilities"), current_equity):
            total_equity_and_liabilities = balance["total_liabilities"] + current_equity
        derived[period] = {
            "net_income": income.get("net_income"),
            "gross_profit": gross_profit,
            "operating_profit": profit,
            "pretax_income": pretax_income,
            "shares": shares,
            "depreciation": depreciation,
            "change_nwc": change_nwc,
            "other_adjustments": other_adjustments,
            "deferred_tax": cash.get("deferred_tax"),
            "acquisitions_disposals": cash.get("acquisitions_disposals"),
            "other_investing_cash_flow": cash.get("other_investing_cash_flow"),
            "cash_flow_investing": cash.get("cash_flow_investing"),
            "shares_issued_repurchase": cash.get("shares_issued_repurchase"),
            "cash_flow_financing": cash.get("cash_flow_financing"),
            "free_cash_flow": None if cfo is None or capex is None else cfo - capex,
            "net_debt": net_debt,
            "change_net_debt": (
                None if net_debt is None or prior_net_debt is None else net_debt - prior_net_debt
            ),
            "total_equity_and_liabilities": total_equity_and_liabilities,
            "cash_conversion": _ratio(cfo, income.get("net_income")),
            "interest_coverage": _ratio(profit, income.get("interest")),
            "roce": _ratio(profit, average_capital),
            "roe": _ratio(income.get("net_income"), average_equity),
            "operating_margin": _ratio(profit, income.get("revenue")),
            "ebitda_margin": _ratio(
                None if profit is None or depreciation is None else profit + depreciation,
                income.get("revenue"),
            ),
            "asset_replacement": _ratio(capex, depreciation),
            "tax_rate": _ratio(income.get("taxes"), pretax_income),
            "net_debt_to_equity": _ratio(net_debt, current_equity),
        }

    def derived_row(label: str, field: str) -> dict:
        return {"指标": label, **{period: derived[period][field] for period in periods}}

    definitions = {
        "营业收入": {"unit": "CNY_100m", "classification": "reported"},
        "毛利润": {"unit": "CNY_100m", "classification": "calculated"},
        "销售及管理等营业费用": {"unit": "CNY_100m", "classification": "reported"},
        "营业利润": {"unit": "CNY_100m", "classification": "calculated"},
        "利息费用": {"unit": "CNY_100m", "classification": "reported"},
        "税前利润": {"unit": "CNY_100m", "classification": "calculated"},
        "所得税费用／（收益）": {"unit": "CNY_100m", "classification": "reported"},
        "净利润": {"unit": "CNY_100m", "classification": "reported"},
        "平均稀释股数": {"unit": "100m_shares", "classification": "reported_or_calculated"},
        "经营活动现金流": {"unit": "CNY_100m", "classification": "reported"},
        "资本开支": {"unit": "CNY_100m", "classification": "reported"},
        "递延税款": {"unit": "CNY_100m", "classification": "unavailable"},
        "收购／处置投资": {"unit": "CNY_100m", "classification": "unavailable"},
        "其他投资现金流": {"unit": "CNY_100m", "classification": "unavailable"},
        "投资活动现金流": {"unit": "CNY_100m", "classification": "reported"},
        "发行／回购股份": {"unit": "CNY_100m", "classification": "unavailable"},
        "融资活动现金流": {"unit": "CNY_100m", "classification": "reported"},
        "股利、利润及利息支出": {
            "unit": "CNY_100m",
            "classification": "reported",
        },
        "现金及等价物净增加额": {
            "unit": "CNY_100m",
            "classification": "reported",
        },
        "折旧摊销": {
            "unit": "CNY_100m",
            "classification": "inferred",
            "formula": "期初固定资产净额 + Capex - 期末固定资产净额（历史期）",
        },
        "营运资本变化": {
            "unit": "CNY_100m",
            "classification": "inferred",
            "formula": "期末经营营运资本 - 期初经营营运资本（历史期）",
        },
        "其他经营调整（净额）": {
            "unit": "CNY_100m",
            "classification": "calculated",
            "formula": "CFO - 净利润 - 折旧摊销 + 营运资本变化",
        },
        "自由现金流": {
            "unit": "CNY_100m",
            "classification": "calculated",
            "formula": "CFO - Capex",
        },
        "净债务变化": {
            "unit": "CNY_100m",
            "classification": "calculated",
            "formula": "期末净债务 - 期初净债务",
        },
    }
    money_labels = (
        "固定资产净额",
        "其他非流动资产",
        "应收账款",
        "存货",
        "现金",
        "其他流动资产",
        "总资产",
        "有息债务",
        "其他负债",
        "总负债",
        "总权益",
        "净债务",
        "权益与负债合计",
    )
    definitions.update(
        {label: {"unit": "CNY_100m", "classification": "reported"} for label in money_labels}
    )
    definitions["净债务"] = {
        "unit": "CNY_100m",
        "classification": "calculated",
        "formula": "有息债务 - 现金",
    }
    ratio_definitions = {
        "资本回报率（ROCE）": "营业利润 / 平均投入资本",
        "净资产收益率（ROE）": "净利润 / 平均权益",
        "营业利润率": "营业利润 / 营业收入",
        "EBITDA 利润率": "(营业利润 + 折旧摊销) / 营业收入",
        "现金实现比率": "CFO / 净利润",
        "资产更新率": "Capex / 折旧摊销",
        "实际税率": "所得税费用 / 税前利润",
        "净债务权益比": "净债务 / 期末权益",
        "利息保障倍数": "营业利润 / 利息费用",
    }
    definitions.update(
        {
            label: {
                "unit": "percent"
                if label not in {"现金实现比率", "资产更新率", "利息保障倍数"}
                else "x",
                "classification": "calculated",
                "formula": formula,
            }
            for label, formula in ratio_definitions.items()
        }
    )

    return {
        "scenario": scenario,
        "periods": periods,
        "definitions": definitions,
        "sections": {
            "利润表": [
                row("营业收入", "income_statement", "revenue"),
                derived_row("毛利润", "gross_profit"),
                row("销售及管理等营业费用", "income_statement", "opex"),
                derived_row("营业利润", "operating_profit"),
                row("利息费用", "income_statement", "interest"),
                derived_row("税前利润", "pretax_income"),
                row("所得税费用／（收益）", "income_statement", "taxes"),
                row("净利润", "income_statement", "net_income"),
                derived_row("平均稀释股数", "shares"),
            ],
            "现金流量表": [
                derived_row("净利润", "net_income"),
                derived_row("折旧摊销", "depreciation"),
                derived_row("营运资本变化", "change_nwc"),
                derived_row("递延税款", "deferred_tax"),
                derived_row("其他经营调整（净额）", "other_adjustments"),
                row("经营活动现金流", "cash_flow", "cfo"),
                row("资本开支", "cash_flow", "capex"),
                derived_row("收购／处置投资", "acquisitions_disposals"),
                derived_row("其他投资现金流", "other_investing_cash_flow"),
                derived_row("投资活动现金流", "cash_flow_investing"),
                derived_row("发行／回购股份", "shares_issued_repurchase"),
                row("股利、利润及利息支出", "cash_flow", "dividends_and_interest"),
                derived_row("融资活动现金流", "cash_flow_financing"),
                derived_row("自由现金流", "free_cash_flow"),
                row("现金及等价物净增加额", "cash_flow", "cash_change"),
                derived_row("净债务", "net_debt"),
                derived_row("净债务变化", "change_net_debt"),
            ],
            "资产负债表": [
                row("固定资产净额", "balance_sheet", "ppe_net"),
                row("其他非流动资产", "balance_sheet", "other_assets"),
                row("应收账款", "balance_sheet", "ar"),
                row("存货", "balance_sheet", "inventory"),
                row("现金", "balance_sheet", "cash"),
                row("其他流动资产", "balance_sheet", "other_current_assets"),
                row("总资产", "balance_sheet", "total_assets"),
                row("有息债务", "balance_sheet", "debt"),
                row("其他负债", "balance_sheet", "other_liabilities"),
                row("总负债", "balance_sheet", "total_liabilities"),
                row("总权益", "balance_sheet", "total_equity"),
                derived_row("净债务", "net_debt"),
                derived_row("权益与负债合计", "total_equity_and_liabilities"),
            ],
            "经营表现": [
                derived_row("资本回报率（ROCE）", "roce"),
                derived_row("净资产收益率（ROE）", "roe"),
                derived_row("营业利润率", "operating_margin"),
                derived_row("EBITDA 利润率", "ebitda_margin"),
            ],
            "盈利质量": [
                derived_row("现金实现比率", "cash_conversion"),
                derived_row("资产更新率", "asset_replacement"),
                derived_row("实际税率", "tax_rate"),
                derived_row("净债务权益比", "net_debt_to_equity"),
                derived_row("利息保障倍数", "interest_coverage"),
            ],
        },
    }
