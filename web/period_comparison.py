"""Like-for-like reporting-period comparison behind one small interface."""

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from tools.financial_extractor import extract_headline
from tools.pdf_parser import parse_pdf

METRIC_LABELS = {
    "revenue": "营业收入",
    "net_income_parent": "归母净利润",
    "net_income_deducted": "扣非归母净利润",
    "cfo": "经营活动现金流",
    "capex": "资本开支",
    "cfi": "投资活动现金流",
    "dividends_and_interest_paid": "股利、利润及利息支出",
    "cff": "融资活动现金流",
    "free_cash_flow": "自由现金流",
    "cash_change": "现金及等价物净增加额",
    "ending_cash": "期末现金及等价物",
    "cash_realization_ratio": "现金实现率",
}

METRIC_ORDER = tuple(METRIC_LABELS)


@dataclass(frozen=True)
class ReportingPeriod:
    year: int
    kind: str
    key: str
    label: str


def parse_period(filename: str) -> ReportingPeriod:
    key_match = re.fullmatch(r"(20\d{2})(Q1|H1|Q3|FY)", filename)
    if key_match:
        year, kind = int(key_match.group(1)), key_match.group(2)
        labels = {"Q1": "一季度", "H1": "半年度", "Q3": "三季度", "FY": "年度"}
        return ReportingPeriod(year, kind, filename, f"{year} {labels[kind]}")
    year_match = re.search(r"(20\d{2})", filename)
    if not year_match:
        raise ValueError(f"无法从文件名识别报告年份：{filename}")
    year = int(year_match.group(1))
    if "一季度" in filename:
        kind, suffix, label = "Q1", "Q1", "一季度"
    elif "半年度" in filename:
        kind, suffix, label = "H1", "H1", "半年度"
    elif "三季度" in filename:
        kind, suffix, label = "Q3", "Q3", "三季度"
    elif "年度报告" in filename:
        kind, suffix, label = "FY", "FY", "年度"
    else:
        raise ValueError(f"无法识别报告期间类型：{filename}")
    return ReportingPeriod(year, kind, f"{year}{suffix}", f"{year} {label}")


def comparable_key(period_key: str) -> str:
    match = re.fullmatch(r"(20\d{2})(Q1|H1|Q3|FY)", period_key)
    if not match:
        raise ValueError(f"无效报告期间：{period_key}")
    return f"{int(match.group(1)) - 1}{match.group(2)}"


def compare_snapshots(current: dict, previous: dict) -> list[dict]:
    current_period, previous_period = (
        parse_period(current["period"]),
        parse_period(previous["period"]),
    )
    if current_period.kind != previous_period.kind:
        raise ValueError("只能比较同口径期间：季度对季度、半年对半年、年度对年度。")
    rows = []
    for metric, value in current["fields"].items():
        prior = previous["fields"].get(metric, {}).get("value")
        actual = value.get("value")
        yoy = None if actual is None or not prior else (actual / prior - 1) * 100
        rows.append({"metric": metric, "current": actual, "previous": prior, "yoy_pct": yoy})
    return rows


def load_period_snapshots(paths: Iterable[Path]) -> list[dict]:
    """Extract each report once; comparative columns inside the report remain the source of truth."""
    snapshots = []
    for path in paths:
        period = parse_period(path.name)
        headline = extract_headline(parse_pdf(path))
        snapshots.append(
            {
                "period": period.key,
                "label": period.label,
                "kind": period.kind,
                "source_path": str(path),
                "source_page": headline.get("source_page"),
                "fields": headline.get("fields", {}),
            }
        )
    return sorted(snapshots, key=lambda item: item["period"])


def load_period_dataset(path: Path) -> dict:
    """Load the versioned period dataset consumed by the web interface."""

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("schema_version") != 2:
        raise ValueError("财务期间数据版本不受支持，请运行 .\\dev.ps1 period-financials。")
    if not isinstance(payload.get("views"), list) or not isinstance(payload.get("gaps"), list):
        raise ValueError("财务期间数据缺少 views 或 gaps。")
    if "metric_gaps" in payload and not isinstance(payload["metric_gaps"], list):
        raise ValueError("财务期间数据的 metric_gaps 格式无效。")
    payload.setdefault("metric_gaps", [])
    return payload


def select_views(dataset: dict, comparison_basis: str) -> list[dict]:
    """Return newest-first views for the selected like-for-like basis."""

    prefixes = {
        "quarter": ("Q1", "Q2", "Q3", "Q4"),
        "half_year": ("H1", "H2"),
        "annual": ("FY",),
    }
    try:
        allowed = prefixes[comparison_basis]
    except KeyError as exc:
        raise ValueError(f"不支持的比较口径：{comparison_basis}") from exc
    return sorted(
        (item for item in dataset["views"] if item.get("span") in allowed),
        key=lambda item: item["key"],
        reverse=True,
    )


def metric_rows(view: dict) -> list[dict]:
    """Translate one period view into display-ready rows without losing audit detail."""

    rows = []
    metrics = view.get("metrics", {})
    for metric in METRIC_ORDER:
        item = metrics.get(metric)
        if not item:
            continue
        is_money = item.get("unit") == "CNY"
        sources = "；".join(
            f"{Path(source['source_path']).name} · P{source['page']}"
            for source in item.get("sources", [])
        )
        rows.append(
            {
                "metric": metric,
                "label": METRIC_LABELS[metric],
                "current_100m": item.get("value") / 1e8 if is_money else item.get("value"),
                "previous_100m": (
                    item.get("previous") / 1e8
                    if is_money and item.get("previous") is not None
                    else item.get("previous")
                ),
                "yoy_pct": item.get("yoy_pct"),
                "unit": "亿元" if is_money else item.get("unit"),
                "formula": item.get("formula") or "披露值",
                "sources": sources,
            }
        )
    return rows
