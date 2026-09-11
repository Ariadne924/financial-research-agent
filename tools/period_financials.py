"""Extract cumulative period financials from one issuer disclosure.

This adapter converts heterogeneous A-share report tables into the small
``CumulativeSnapshot`` interface used by ``financial_core.reporting_periods``.
Every extracted value keeps the PDF page where the reported number appears.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, replace
from pathlib import Path

from financial_core.reporting_periods import CumulativeSnapshot, build_period_views
from tools.pdf_parser import ParsedPdf, parse_pdf


class PeriodExtractionError(ValueError):
    """The disclosure cannot satisfy the cumulative-period interface."""


_HEADLINE_LABELS = {
    "revenue": "营业收入",
    "net_income_parent": "归属于上市公司股东的净利润",
    "net_income_deducted": "归属于上市公司股东的扣除非经常性损益的净利润",
    "cfo": "经营活动产生的现金流量净额",
}

_CASH_FLOW_LABELS = {
    "cfo": "经营活动产生的现金流量净额",
    "capex": "购建固定资产、无形资产和其他长期资产支付的现金",
    "cfi": "投资活动产生的现金流量净额",
    "dividends_and_interest_paid": "分配股利、利润或偿付利息支付的现金",
    "cff": "筹资活动产生的现金流量净额",
    "cash_change": "现金及现金等价物净增加额",
    "ending_cash": "期末现金及现金等价物余额",
}

_EXPECTED_METRICS = tuple(_HEADLINE_LABELS) + tuple(
    metric for metric in _CASH_FLOW_LABELS if metric != "cfo"
)
_PERIOD_SUFFIX = {3: "Q1", 6: "H1", 9: "YTD9", 12: "FY"}


def _norm(value: object) -> str:
    compact = re.sub(r"\s+", "", "" if value is None else str(value))
    return compact.replace("所支付", "支付")


def _money_values(row: list) -> list[float]:
    values = []
    for cell in row:
        text = "" if cell is None else str(cell).strip()
        compact = re.sub(r"\s+", "", text)
        if not compact or compact.endswith("%"):
            continue
        normalized = compact.replace(",", "")
        if not re.fullmatch(r"[-+]?\d+(?:\.\d+)?", normalized):
            continue
        values.append(float(normalized))
    return values


def _label_fragment(row: list) -> str:
    fragments = []
    for cell in row:
        text = "" if cell is None else str(cell).strip()
        compact = re.sub(r"\s+", "", text)
        if not compact or compact.endswith("%"):
            continue
        if re.fullmatch(r"[-+]?\d[\d,]*(?:\.\d+)?", compact):
            continue
        fragments.append(text)
    return _norm("".join(fragments))


def _find_table_metric(
    table: list[list],
    target: str,
    *,
    allow_terminal_prefix: bool = False,
) -> list[float] | None:
    normalized_target = _norm(target)
    for start in range(len(table)):
        buffer = ""
        values: list[float] = []
        matched = False
        for row in table[start : start + 8]:
            fragment = _label_fragment(row)
            row_values = _money_values(row)
            if matched:
                if fragment:
                    break
                values.extend(row_values)
                if values:
                    return values
                continue
            if not fragment:
                if buffer:
                    if row_values:
                        values.extend(row_values)
                        continue
                    break
                continue
            buffer += fragment
            values.extend(row_values)
            if normalized_target in buffer:
                matched = True
                if values:
                    return values
            if not normalized_target.startswith(buffer):
                break
        if (
            allow_terminal_prefix
            and values
            and normalized_target.startswith(buffer)
            and len(buffer) >= max(8, int(len(normalized_target) * 0.55))
        ):
            # Some older PDF tables end a page after a distinctive label prefix,
            # while placing the current-period number on that same final row.
            return values
    return None


def _period_from_name(name: str) -> tuple[int, int]:
    match = re.search(r"(20\d{2})", name)
    if not match:
        raise PeriodExtractionError(f"无法从文件名识别报告年份：{name}")
    year = int(match.group(1))
    if "一季度" in name or "第一季度" in name:
        return year, 3
    if "半年度" in name:
        return year, 6
    if "三季度" in name or "第三季度" in name:
        return year, 9
    if "年度报告" in name:
        return year, 12
    raise PeriodExtractionError(f"无法从文件名识别累计报告期：{name}")


def _extract_headline(parsed: ParsedPdf, months: int) -> tuple[dict[str, float], dict[str, int]]:
    page_number = parsed.find_page("主要会计数据") or parsed.find_page("主要财务数据")
    if page_number is None:
        raise PeriodExtractionError("未找到『主要会计数据』页。")
    page = parsed.page(page_number)
    if page is None:
        raise PeriodExtractionError("主要会计数据页超出 PDF 页码范围。")
    values = {}
    pages = {}
    for metric, label in _HEADLINE_LABELS.items():
        matches = None
        for table in page.tables:
            matches = _find_table_metric(table, label)
            if matches:
                break
        if not matches:
            continue
        value_index = len(matches) // 2 if months == 9 and len(matches) >= 2 else 0
        values[metric] = matches[value_index]
        pages[metric] = page_number
    return values, pages


def _cash_flow_start(parsed: ParsedPdf) -> int | None:
    titles = ("合并年初到报告期末现金流量表", "合并现金流量表")
    for page in parsed.pages:
        compact = _norm(page.text)
        if any(title in compact for title in titles):
            return page.num
    return None


def _extract_cash_flow(parsed: ParsedPdf) -> tuple[dict[str, float], dict[str, int]]:
    start = _cash_flow_start(parsed)
    if start is None:
        return {}, {}
    values = {}
    pages = {}
    last_page = min(len(parsed.pages), start + 2)
    for metric, label in _CASH_FLOW_LABELS.items():
        for page_number in range(start, last_page + 1):
            page = parsed.page(page_number)
            if page is None:
                continue
            match = None
            for table in page.tables:
                match = _find_table_metric(
                    table,
                    label,
                    allow_terminal_prefix=metric == "capex",
                )
                if match:
                    break
            if match:
                values[metric] = match[0]
                pages[metric] = page_number
                break
    return values, pages


def extract_cumulative_snapshot(path: Path) -> CumulativeSnapshot:
    """Return cumulative flow metrics and exact PDF page locations."""

    source = Path(path)
    year, months = _period_from_name(source.name)
    parsed = parse_pdf(source)
    if parsed.is_scan:
        raise PeriodExtractionError(f"报告缺少可用文字层，需要 OCR：{source.name}")
    values, pages = _extract_headline(parsed, months)
    cash_values, cash_pages = _extract_cash_flow(parsed)
    point_values = {}
    point_pages = {}
    if "ending_cash" in cash_values:
        point_values["ending_cash"] = cash_values.pop("ending_cash")
        point_pages["ending_cash"] = cash_pages.pop("ending_cash")
    values.update(cash_values)
    pages.update(cash_pages)
    if "revenue" not in values:
        raise PeriodExtractionError(f"未提取到累计营业收入：{source.name}")
    if "cfo" not in values:
        raise PeriodExtractionError(f"未提取到累计经营现金流：{source.name}")
    return CumulativeSnapshot(
        year=year,
        months=months,
        flow_values=values,
        source_path=source.as_posix(),
        source_pages=pages,
        point_values=point_values,
        point_source_pages=point_pages,
    )


def discover_report_paths(data_dir: Path) -> list[Path]:
    """Return annual reports and interim-period sources from the controlled corpus."""

    root = Path(data_dir)
    annual = (root / "01_annual_reports").glob("*.pdf")
    interim = (root / "02_interim_reports").glob("*.pdf")
    return sorted((*annual, *interim), key=lambda path: path.as_posix())


def build_period_dataset(paths, *, corpus_root: Path) -> dict:
    """Build the versioned, JSON-ready comparison dataset from controlled PDFs."""

    root = Path(corpus_root).resolve()
    snapshots = []
    gaps = []
    metric_gaps = []
    fingerprints = []
    for path in sorted((Path(item) for item in paths), key=lambda item: item.name):
        resolved = path.resolve()
        try:
            relative = resolved.relative_to(root).as_posix()
        except ValueError as exc:
            raise PeriodExtractionError(f"报告不在受控语料目录中：{resolved}") from exc
        fingerprints.append(f"{relative}:{hashlib.sha256(resolved.read_bytes()).hexdigest()}")
        try:
            snapshot = extract_cumulative_snapshot(resolved)
        except PeriodExtractionError as exc:
            gaps.append(
                {
                    "source_path": relative,
                    "reason": str(exc),
                }
            )
            continue
        snapshots.append(replace(snapshot, source_path=relative))
        available = set(snapshot.flow_values) | set(snapshot.point_values)
        missing_metrics = [metric for metric in _EXPECTED_METRICS if metric not in available]
        if missing_metrics:
            metric_gaps.append(
                {
                    "period": f"{snapshot.year}{_PERIOD_SUFFIX[snapshot.months]}",
                    "source_path": relative,
                    "missing_metrics": missing_metrics,
                    "reason": "指标未从可读披露中提取；应视为未知而非零。",
                }
            )
    views = build_period_views(snapshots)
    fingerprint = hashlib.sha256("\n".join(fingerprints).encode()).hexdigest()
    return {
        "schema_version": 2,
        "issuer": {"name": "云南锗业", "ticker": "002428.SZ"},
        "source_fingerprint": fingerprint,
        "disclosures": [asdict(item) for item in snapshots],
        "views": [asdict(item) for item in views],
        "gaps": gaps,
        "metric_gaps": metric_gaps,
    }


__all__ = [
    "PeriodExtractionError",
    "build_period_dataset",
    "discover_report_paths",
    "extract_cumulative_snapshot",
]


def main() -> int:
    from config import settings

    paths = discover_report_paths(settings.DATA_DIR)
    dataset = build_period_dataset(paths, corpus_root=settings.DATA_DIR)
    output = settings.DATA_DIR / "interim_financials.v2.json"
    output.write_text(json.dumps(dataset, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[完成] 披露={len(dataset['disclosures'])}，"
        f"可比期间={len(dataset['views'])}，缺口={len(dataset['gaps'])}"
    )
    print(f"[产物] {output}")
    for gap in dataset["gaps"]:
        print(f"[缺口] {gap['source_path']}: {gap['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
