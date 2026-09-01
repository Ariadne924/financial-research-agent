# -*- coding: utf-8 -*-
"""Like-for-like reporting-period comparison behind one small interface."""
from dataclasses import dataclass
import re
from pathlib import Path
from typing import Dict, Iterable

from tools.financial_extractor import extract_headline
from tools.pdf_parser import parse_pdf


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


def compare_snapshots(current: Dict, previous: Dict) -> list[Dict]:
    current_period, previous_period = parse_period(current["period"]), parse_period(previous["period"])
    if current_period.kind != previous_period.kind:
        raise ValueError("只能比较同口径期间：季度对季度、半年对半年、年度对年度。")
    rows = []
    for metric, value in current["fields"].items():
        prior = previous["fields"].get(metric, {}).get("value")
        actual = value.get("value")
        yoy = None if actual is None or not prior else (actual / prior - 1) * 100
        rows.append({"metric": metric, "current": actual, "previous": prior, "yoy_pct": yoy})
    return rows


def load_period_snapshots(paths: Iterable[Path]) -> list[Dict]:
    """Extract each report once; comparative columns inside the report remain the source of truth."""
    snapshots = []
    for path in paths:
        period = parse_period(path.name)
        headline = extract_headline(parse_pdf(path))
        snapshots.append({
            "period": period.key,
            "label": period.label,
            "kind": period.kind,
            "source_path": str(path),
            "source_page": headline.get("source_page"),
            "fields": headline.get("fields", {}),
        })
    return sorted(snapshots, key=lambda item: item["period"])
