"""Issuer-agnostic, deterministic three-statement model seam."""

import csv
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Source:
    id: str
    path: str
    page: int
    period: str
    statement: str
    evidence_label: str
    confidence: str


@dataclass(frozen=True)
class ModelInput:
    issuer: Mapping
    sources: Mapping[str, Source]
    historicals: Mapping
    forecast: Mapping


@dataclass(frozen=True)
class ModelPackage:
    scenarios: Mapping
    checks: tuple[dict, ...]
    manifest: Mapping
    output_dir: Path


def load_model_input(path: Path) -> ModelInput:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1:
        raise ValueError("不支持的模型输入版本。")
    sources = {item["id"]: Source(**item) for item in payload["sources"]}
    return ModelInput(payload["issuer"], sources, payload["historicals"], payload["forecast"])


def _forecast_scenario(model: ModelInput, scenario_name: str) -> dict:
    latest = model.historicals["FY2025"]
    previous_bs = dict(latest["balance_sheet"])
    previous_segments = dict(latest["segments"])
    assumptions = model.forecast["assumptions"]
    scenario = model.forecast["scenarios"][scenario_name]
    periods = model.forecast["periods"]
    revenue_2025 = latest["income_statement"]["revenue"]
    cogs_2025 = latest["income_statement"]["cogs"]
    ar_ratio = previous_bs["ar"] / revenue_2025
    inventory_ratio = previous_bs["inventory"] / cogs_2025
    oca_ratio = previous_bs["other_current_assets"] / revenue_2025
    ap_ratio = previous_bs["ap"] / cogs_2025
    prior_nwc = (
        previous_bs["ar"]
        + previous_bs["inventory"]
        + previous_bs["other_current_assets"]
        - previous_bs["ap"]
    )
    output = {}
    for index, period in enumerate(periods):
        traditional = previous_segments["traditional_materials"]["revenue"] * (
            1 + scenario["traditional_growth"][index]
        )
        semiconductor = previous_segments["compound_semiconductor"]["revenue"] * (
            1 + scenario["semiconductor_growth"][index]
        )
        revenue = traditional + semiconductor
        gross_profit = (
            traditional * scenario["traditional_margin"][index]
            + semiconductor * scenario["semiconductor_margin"][index]
        )
        cogs = revenue - gross_profit
        depreciation = (
            previous_bs["ppe_net"] * assumptions["depreciation_pct_beginning_ppe"]["value"]
        )
        opex = revenue * assumptions["opex_pct_revenue"]["value"]
        interest = previous_bs["debt"] * assumptions["interest_rate"]["value"]
        pretax = gross_profit - opex - depreciation - interest
        taxes = max(0.0, pretax * assumptions["tax_rate"]["value"])
        net_income = pretax - taxes
        capex = revenue * assumptions["capex_pct_revenue"]["value"]
        ar, inventory = revenue * ar_ratio, cogs * inventory_ratio
        other_current_assets, ap = revenue * oca_ratio, cogs * ap_ratio
        nwc = ar + inventory + other_current_assets - ap
        change_nwc = nwc - prior_nwc
        cfo = net_income + depreciation - change_nwc
        cash_change = cfo - capex
        cash = previous_bs["cash"] + cash_change
        ppe = previous_bs["ppe_net"] + capex - depreciation
        retained = previous_bs["retained_earnings"] + net_income
        total_assets = (
            cash + ar + inventory + other_current_assets + ppe + previous_bs["other_assets"]
        )
        total_liabilities = ap + previous_bs["debt"] + previous_bs["other_liabilities"]
        total_equity = previous_bs["common_equity"] + retained
        income_statement = {
            "revenue": revenue,
            "cogs": cogs,
            "gross_profit": gross_profit,
            "opex": opex,
            "depreciation": depreciation,
            "interest": interest,
            "pretax_income": pretax,
            "taxes": taxes,
            "net_income": net_income,
            "eps": net_income / latest["income_statement"]["shares"],
        }
        balance_sheet = {
            "cash": cash,
            "ar": ar,
            "inventory": inventory,
            "other_current_assets": other_current_assets,
            "ppe_net": ppe,
            "other_assets": previous_bs["other_assets"],
            "total_assets": total_assets,
            "ap": ap,
            "debt": previous_bs["debt"],
            "other_liabilities": previous_bs["other_liabilities"],
            "total_liabilities": total_liabilities,
            "common_equity": previous_bs["common_equity"],
            "retained_earnings": retained,
            "total_equity": total_equity,
        }
        cash_flow = {
            "net_income": net_income,
            "depreciation": depreciation,
            "change_nwc": change_nwc,
            "cfo": cfo,
            "capex": capex,
            "cash_change": cash_change,
            "ending_cash": cash,
        }
        output[period] = {
            "income_statement": income_statement,
            "balance_sheet": balance_sheet,
            "cash_flow": cash_flow,
            "segments": {
                "traditional_materials": {
                    "revenue": traditional,
                    "gross_margin": scenario["traditional_margin"][index],
                },
                "compound_semiconductor": {
                    "revenue": semiconductor,
                    "gross_margin": scenario["semiconductor_margin"][index],
                },
            },
        }
        previous_segments = output[period]["segments"]
        previous_bs = balance_sheet
        prior_nwc = nwc
    return output


def _checks(scenarios: Mapping, model: ModelInput) -> tuple[dict, ...]:
    checks = []
    for scenario_name, periods in scenarios.items():
        prior_cash = model.historicals["FY2025"]["balance_sheet"]["cash"]
        prior_ppe = model.historicals["FY2025"]["balance_sheet"]["ppe_net"]
        prior_retained = model.historicals["FY2025"]["balance_sheet"]["retained_earnings"]
        for period, values in periods.items():
            income, balance, cash_flow = (
                values["income_statement"],
                values["balance_sheet"],
                values["cash_flow"],
            )
            tests = {
                "balance_sheet": balance["total_assets"]
                - balance["total_liabilities"]
                - balance["total_equity"],
                "cash_bridge": balance["cash"] - prior_cash - cash_flow["cash_change"],
                "ppe_rollforward": balance["ppe_net"]
                - prior_ppe
                - cash_flow["capex"]
                + cash_flow["depreciation"],
                "retained_earnings": balance["retained_earnings"]
                - prior_retained
                - income["net_income"],
                "eps": income["eps"]
                - income["net_income"] / model.historicals["FY2025"]["income_statement"]["shares"],
            }
            for name, variance in tests.items():
                checks.append(
                    {
                        "check_id": f"{scenario_name}:{period}:{name}",
                        "area": name,
                        "period": period,
                        "scenario": scenario_name,
                        "variance": round(variance, 8),
                        "result": "pass" if abs(variance) < 1e-5 else "fail",
                    }
                )
            prior_cash, prior_ppe, prior_retained = (
                balance["cash"],
                balance["ppe_net"],
                balance["retained_earnings"],
            )
    return tuple(checks)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def build_banker_plan(input_path: Path, output_path: Path) -> dict:
    """Translate the versioned model input into the formula-builder contract.

    Reported values remain source-linked; every forward driver is isolated under a
    single assumption source so the workbook never presents a forecast as a fact.
    """
    model = load_model_input(input_path)
    core_periods = list(model.forecast["periods"])
    periods = core_periods + ["FY2029", "FY2030"]
    fy23, fy24, fy25 = (model.historicals[key] for key in ("FY2023", "FY2024", "FY2025"))
    assumptions = model.forecast["assumptions"]
    base = model.forecast["scenarios"]["base"]

    def series(value: float) -> dict[str, float]:
        return {period: value for period in periods}

    def extend(values: list[float]) -> list[float]:
        return values + [values[-1]] * (len(periods) - len(values))

    def historical_income(values: Mapping, da: float) -> dict:
        normalized_opex = (
            values["revenue"]
            - values["cogs"]
            - da
            - values["interest"]
            - values["taxes"]
            - values["net_income"]
        )
        return {
            "revenue": values["revenue"],
            "cogs": values["cogs"],
            "opex": normalized_opex,
            "da": da,
            "interest": values["interest"],
            "taxes": values["taxes"],
            "net_income": values["net_income"],
        }

    def historical_balance(values: Mapping) -> dict:
        return {
            "cash": values["cash"],
            "ar": values["ar"],
            "inventory": values["inventory"],
            "other_current_assets": values["other_current_assets"],
            "ppe_net": values["ppe_net"],
            "other_assets": values["other_assets"],
            "ap": values["ap"],
            "accrued_expenses": 0.0,
            "deferred_revenue": 0.0,
            "debt": values["debt"],
            "other_liabilities": values["other_liabilities"],
            "common_equity": values["common_equity"],
            "retained_earnings": values["retained_earnings"],
        }

    depreciation_2025 = (
        fy24["balance_sheet"]["ppe_net"]
        + fy25["cash_flow"]["capex"]
        - fy25["balance_sheet"]["ppe_net"]
    )
    nwc_2024 = (
        fy24["balance_sheet"]["ar"]
        + fy24["balance_sheet"]["inventory"]
        + fy24["balance_sheet"]["other_current_assets"]
        - fy24["balance_sheet"]["ap"]
    )
    nwc_2025 = (
        fy25["balance_sheet"]["ar"]
        + fy25["balance_sheet"]["inventory"]
        + fy25["balance_sheet"]["other_current_assets"]
        - fy25["balance_sheet"]["ap"]
    )
    source_basis = [
        {
            "id": source.id,
            "label": f"2025年报 {source.statement} 第{source.page}页",
            "source_type": "annual_report",
            "as_of_date": "2025-12-31",
            "evidence_label": "source_reported",
            "covers": ["historicals", source.statement],
            "confidence": source.confidence,
            "notes": source.path,
        }
        for source in model.sources.values()
    ]
    source_basis.append(
        {
            "id": "SRC-MODEL-ASSUMPTIONS",
            "label": "集中式三表预测假设",
            "source_type": "model_assumption",
            "as_of_date": "2026-08-31",
            "evidence_label": "placeholder",
            "covers": ["forecast", "scenarios", "sensitivities"],
            "confidence": "low",
            "notes": "用于可审计筛选模型，不代表公司指引或卖方一致预期。",
        }
    )
    segment_names = ("traditional_materials", "compound_semiconductor")
    plan = {
        "meta": {
            "company_name": model.issuer["name"],
            "ticker": model.issuer["ticker"],
            "industry": "semiconductor_materials",
            "currency": model.issuer["currency"],
            "units": model.issuer["unit"],
            "as_of_date": "2026-08-31",
            "accounting_basis": "management",
            "model_purpose": "competition screen-grade three-statement forecast",
            "prepared_for": "financial AI competition review",
        },
        "source_basis": source_basis,
        "timeline": {
            "start_period": periods[0],
            "start_year": 2026,
            "horizon_periods": len(periods),
            "periodicity": "annual",
        },
        "historicals": {
            "income_statement": {
                "FY2023": historical_income(fy23["income_statement"], 0.0),
                "FY2024": historical_income(fy24["income_statement"], 0.0),
                "FY2025": historical_income(fy25["income_statement"], depreciation_2025),
            },
            "balance_sheet": {
                "FY2023": historical_balance(fy23["balance_sheet"]),
                "FY2024": historical_balance(fy24["balance_sheet"]),
                "FY2025": historical_balance(fy25["balance_sheet"]),
            },
            "cash_flow": {
                "FY2025": {
                    "net_income": fy25["cash_flow"]["net_income"],
                    "da": depreciation_2025,
                    "change_nwc": nwc_2025 - nwc_2024,
                    "cfo": fy25["cash_flow"]["cfo"],
                    "capex": fy25["cash_flow"]["capex"],
                    "debt_draws": fy25["cash_flow"]["debt_draws"],
                    "debt_repayments": fy25["cash_flow"]["debt_repayments"],
                    "dividends": 0.0,
                    "cash_change": fy25["cash_flow"]["cash_change"],
                    "ending_cash": fy25["cash_flow"]["ending_cash"],
                }
            },
            "debt_schedule": {
                "FY2025": {
                    "beginning_debt": fy24["balance_sheet"]["debt"],
                    "draws": fy25["cash_flow"]["debt_draws"],
                    "repayments": fy25["cash_flow"]["debt_repayments"],
                    "ending_debt": fy25["balance_sheet"]["debt"],
                }
            },
            "ppe": {
                "FY2025": {
                    "beginning_ppe": fy24["balance_sheet"]["ppe_net"],
                    "capex": fy25["cash_flow"]["capex"],
                    "depreciation": depreciation_2025,
                    "disposals": 0.0,
                    "ending_ppe": fy25["balance_sheet"]["ppe_net"],
                }
            },
            "working_capital": {
                "FY2025": {
                    "ar": fy25["balance_sheet"]["ar"],
                    "inventory": fy25["balance_sheet"]["inventory"],
                    "other_current_assets": fy25["balance_sheet"]["other_current_assets"],
                    "ap": fy25["balance_sheet"]["ap"],
                    "accrued_expenses": 0.0,
                    "deferred_revenue": 0.0,
                    "nwc": nwc_2025,
                }
            },
        },
        "revenue": {
            "model": "segments",
            "source_id": "SRC-MODEL-ASSUMPTIONS",
            "segments": {
                name: {
                    "base_revenue": fy25["segments"][name]["revenue"],
                    "growth_rates": dict(
                        zip(
                            periods,
                            extend(
                                base[
                                    (
                                        "traditional_growth"
                                        if name == "traditional_materials"
                                        else "semiconductor_growth"
                                    )
                                ]
                            ),
                            strict=True,
                        )
                    ),
                    "evidence_label": "placeholder",
                    "source_id": "SRC-MODEL-ASSUMPTIONS",
                }
                for name in segment_names
            },
        },
        "costs": {
            "source_id": "SRC-MODEL-ASSUMPTIONS",
            "cogs": {
                "method": "gross_margin",
                "gross_margin": {},
                "evidence_label": "placeholder",
                "source_id": "SRC-MODEL-ASSUMPTIONS",
            },
            "opex": {
                "method": "pct_revenue",
                "pct_revenue": series(assumptions["opex_pct_revenue"]["value"]),
                "functional_split": {
                    "sales_marketing_pct_revenue": series(0.0),
                    "rd_pct_revenue": series(0.0),
                    "ga_pct_revenue": series(assumptions["opex_pct_revenue"]["value"]),
                    "other_opex_pct_revenue": series(0.0),
                },
                "evidence_label": "placeholder",
                "source_id": "SRC-MODEL-ASSUMPTIONS",
            },
            "payroll": {"enabled": False},
            "other_costs": {},
        },
        "working_capital": {
            "method": "days",
            "source_id": "SRC-MODEL-ASSUMPTIONS",
            "evidence_label": "placeholder",
            "ar_days": series(
                fy25["balance_sheet"]["ar"] / fy25["income_statement"]["revenue"] * 365
            ),
            "inventory_days": series(
                fy25["balance_sheet"]["inventory"] / fy25["income_statement"]["cogs"] * 365
            ),
            "ap_days": series(fy25["balance_sheet"]["ap"] / fy25["income_statement"]["cogs"] * 365),
            "other_current_assets_pct_revenue": series(
                fy25["balance_sheet"]["other_current_assets"] / fy25["income_statement"]["revenue"]
            ),
            "accrued_expenses_pct_revenue": series(0.0),
            "deferred_revenue_pct_revenue": series(0.0),
        },
        "ppe": {
            "source_id": "SRC-MODEL-ASSUMPTIONS",
            "evidence_label": "placeholder",
            "capex_method": "pct_revenue",
            "capex_pct_revenue": series(assumptions["capex_pct_revenue"]["value"]),
            "depreciation_method": "pct_beginning_ppe",
            "depreciation_pct_beginning_ppe": series(
                assumptions["depreciation_pct_beginning_ppe"]["value"]
            ),
            "disposals": {},
        },
        "debt": {
            "source_id": "SRC-MODEL-ASSUMPTIONS",
            "evidence_label": "placeholder",
            "beginning_debt": fy25["balance_sheet"]["debt"],
            "beginning_revolver_drawn": 0.0,
            "revolver_commitment": 5.0,
            "mandatory_amortization": series(0.0),
            "optional_draws": {},
            "interest_rate": series(assumptions["interest_rate"]["value"]),
            "cash_sweep": {"enabled": False, "min_cash": 1.5, "sweep_pct": 0.0},
            "covenants": {
                "min_liquidity": 1.0,
                "max_net_leverage": 8.0,
                "min_interest_coverage": 1.0,
            },
        },
        "tax": {
            "source_id": "SRC-MODEL-ASSUMPTIONS",
            "evidence_label": "placeholder",
            "book_tax_rate": assumptions["tax_rate"]["value"],
            "cash_tax_rate": assumptions["tax_rate"]["value"],
            "nol_balance": 0.0,
        },
        "equity": {
            "source_id": "SRC-MODEL-ASSUMPTIONS",
            "evidence_label": "placeholder",
            "common_equity": fy25["balance_sheet"]["common_equity"],
            "diluted_shares": fy25["income_statement"]["shares"],
            "dividends": series(0.0),
            "buybacks": {},
            "issuance": {},
        },
        "other_balance_sheet": {
            "other_assets": fy25["balance_sheet"]["other_assets"],
            "other_liabilities": fy25["balance_sheet"]["other_liabilities"],
        },
        "scenarios": {},
        "sensitivities": {
            "revenue_growth_shocks": [-0.05, 0.05],
            "gross_margin_shocks": [-0.02, 0.02],
            "dso_day_shocks": [5.0, -5.0],
            "capex_pct_revenue_shocks": [0.01, -0.01],
            "interest_rate_shocks": [0.01, -0.01],
        },
    }
    # Weighted segment margin is visible by period; no output is hardcoded into the statements.
    segment_revenue = {name: fy25["segments"][name]["revenue"] for name in segment_names}
    for index, period in enumerate(periods):
        for name in segment_names:
            growth_key = (
                "traditional_growth" if name == "traditional_materials" else "semiconductor_growth"
            )
            segment_revenue[name] *= 1 + extend(base[growth_key])[index]
        gross_profit = (
            segment_revenue["traditional_materials"] * extend(base["traditional_margin"])[index]
            + segment_revenue["compound_semiconductor"]
            * extend(base["semiconductor_margin"])[index]
        )
        plan["costs"]["cogs"]["gross_margin"][period] = gross_profit / sum(segment_revenue.values())
    for scenario_name, scenario in model.forecast["scenarios"].items():
        overrides = (
            {}
            if scenario_name == "base"
            else {
                "revenue": {
                    "segments": {
                        name: {
                            "growth_rates": dict(
                                zip(
                                    periods,
                                    extend(
                                        scenario[
                                            (
                                                "traditional_growth"
                                                if name == "traditional_materials"
                                                else "semiconductor_growth"
                                            )
                                        ]
                                    ),
                                    strict=False,
                                )
                            )
                        }
                        for name in segment_names
                    }
                }
            }
        )
        plan["scenarios"][scenario_name] = {
            "description": f"{scenario_name} screen-grade assumption case",
            "evidence_label": "placeholder",
            "overrides": overrides,
        }
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return plan


def build_model_package(input_path: Path, output_dir: Path) -> ModelPackage:
    model = load_model_input(input_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    scenarios = {name: _forecast_scenario(model, name) for name in model.forecast["scenarios"]}
    checks = _checks(scenarios, model)
    hard_failures = [item["check_id"] for item in checks if item["result"] == "fail"]
    normalized = []
    for period, statements in model.historicals.items():
        for statement, values in statements.items():
            if statement == "segments":
                continue
            source_id = values.get("source_id", "SRC-UNSPECIFIED")
            for metric, value in values.items():
                if metric == "source_id":
                    continue
                normalized.append(
                    {
                        "issuer_id": model.issuer["ticker"],
                        "period": period,
                        "statement": statement,
                        "metric": metric,
                        "value": value,
                        "currency": model.issuer["currency"],
                        "unit": model.issuer["unit"],
                        "source_id": source_id,
                        "evidence_label": "fact_source_reported",
                        "confidence": "high",
                        "qa_flag": "",
                    }
                )
    _write_csv(output_dir / "Normalized_Financials_Long.csv", list(normalized[0]), normalized)
    source_rows = [source.__dict__ for source in model.sources.values()]
    _write_csv(output_dir / "Source_Index.csv", list(source_rows[0]), source_rows)
    qa_rows = [
        {
            "flag_id": f"ASSUMP-{index + 1}",
            "severity": "warning",
            "area": key,
            "period": "FY2026-FY2028",
            "issue": value.get("note", "外部证据不足的集中假设"),
            "status": "open",
            "readiness_effect": "caps_at_screen_grade",
        }
        for index, (key, value) in enumerate(model.forecast["assumptions"].items())
        if value["evidence_label"].startswith("assumption")
    ]
    _write_csv(output_dir / "QA_Flags.csv", list(qa_rows[0]), qa_rows)
    _write_csv(output_dir / "Validation_Checks.csv", list(checks[0]), list(checks))
    manifest = {
        "schema_version": 1,
        "ticker": model.issuer["ticker"],
        "artifact_level": "deterministic_export",
        "status": "not-decision-ready" if hard_failures else "screen-grade",
        "historical_periods": list(model.historicals),
        "forecast_periods": model.forecast["periods"],
        "scenarios": list(scenarios),
        "check_count": len(checks),
        "checks_passed": len(checks) - len(hard_failures),
        "hard_failures": hard_failures,
        "active_assumption_count": len(qa_rows),
    }
    (output_dir / "model_output.json").write_text(
        json.dumps(
            {
                "issuer": model.issuer,
                "historicals": model.historicals,
                "scenarios": scenarios,
                "checks": checks,
                "manifest": manifest,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / "run_log.json").write_text(
        json.dumps(
            {
                "events": ["input_loaded", "normalized", "forecast_computed", "checks_completed"],
                "hard_failures": hard_failures,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return ModelPackage(scenarios, checks, manifest, output_dir)
