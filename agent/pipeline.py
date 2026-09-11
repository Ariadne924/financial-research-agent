"""核心引擎 pipeline：解析 → 提取 → 计算 → 输出 + 溯源日志。

运行方式（在项目根目录）：
    python -m agent.pipeline

流程对 data/01_annual_reports/ 下全部年报执行，输出：
    logs/output/consolidated.json   结构化结果
    logs/output/summary.md          人类可读摘要
    logs/trace_<runid>.jsonl        溯源日志（文件访问/工具调用/计算/结果生成）
"""

import json
import time
from datetime import datetime
from pathlib import Path

from computation import financial_calc
from computation.ml_benchmark import run_project_risk_benchmark
from config import settings
from tools import financial_extractor
from tools.pdf_parser import parse_pdf

# 市场一致预期（元），来自 08_golden_set 手动分析笔记（事实，来源可溯源）
# 2025 年：华泰年报点评预期归母净利 0.86 亿（实际 2014.60 万，远低）
MARKET_EXPECTED = {
    2025: {"net_profit_attr": 86_000_000, "source": "华泰证券 2026-04-26 年报点评预期 0.86 亿"},
}
# 可选：各年 CPI（%），待补
CPI = {}


class TraceLogger:
    """溯源日志：记录文件访问、工具调用、计算过程、结果生成。"""

    def __init__(self, run_id: str):
        self.run_id = run_id
        self.events = []

    def log(self, etype: str, **data):
        self.events.append(
            {"t": datetime.now().isoformat(timespec="seconds"), "type": etype, **data}
        )

    def save(self, log_dir: Path) -> Path:
        log_dir.mkdir(parents=True, exist_ok=True)
        path = log_dir / f"trace_{self.run_id}.jsonl"
        with open(path, "w", encoding="utf-8") as f:
            for e in self.events:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        return path


def run_annual_report(
    report_path: Path, trace: TraceLogger, cpi_pct=None, expected: dict = None
) -> dict:
    """对一份年报跑全链路，返回结构化结果。"""
    year = _year_from_name(report_path.stem)
    trace.log("run_start", file=str(report_path), year=year)

    # 1) 解析
    trace.log("tool_call", tool="pdf_parser.parse_pdf", args={"path": str(report_path)})
    parsed = parse_pdf(report_path)
    trace.log(
        "file_access",
        path=str(report_path),
        pages=len(parsed.pages),
        is_scan=parsed.is_scan,
        parser=parsed.parser,
    )
    if parsed.is_scan:
        trace.log("warning", msg="PDF 判定为扫描件，文本提取不可用，需 OCR（后续迭代）")

    # 2) 提取
    trace.log("tool_call", tool="financial_extractor.extract_all", args={"use_llm": True})
    extracted = financial_extractor.extract_all(parsed)
    headline = extracted["headline"].get("fields", {})
    trace.log(
        "result",
        stage="extract",
        headline_fields=sorted(headline),
        segments=len(extracted["segments"].get("segments", [])),
        gross_margins=len(extracted["gross_margins"].get("gross_margins", [])),
    )

    # 3) 计算
    calc = financial_calc.calc_summary(headline, cpi_pct=cpi_pct, expected=expected)
    for key, item in calc.items():
        trace.log(
            "computation",
            field=key,
            formula=item.get("yoy_formula"),
            result=item.get("yoy_pct"),
            real_growth=item.get("real_growth_pct"),
            beat=item.get("beat", {}).get("verdict"),
        )

    # 4) 输出
    result = {
        "year": year,
        "report": extracted["report"],
        "headline_fields": headline,
        "segments": extracted["segments"].get("segments", []),
        "gross_margins": extracted["gross_margins"].get("gross_margins", []),
        "calc": calc,
        "llm_verification": extracted.get("llm_verification"),
        "expected_source": (expected or {}).get("_source"),
    }
    trace.log("result_generated", year=year, output_keys=sorted(result))
    return result


def _year_from_name(stem: str) -> int:
    import re

    m = re.search(r"(20\d{2})", stem)
    return int(m.group(1)) if m else 0


def run_all() -> dict:
    """跑 data/01_annual_reports/ 下全部年报。"""
    run_id = time.strftime("%Y%m%d_%H%M%S")
    trace = TraceLogger(run_id)
    trace.log("run_all_start", corpus="data/01_annual_reports")

    report_dir = settings.DATA_DIR / "01_annual_reports"
    pdfs = sorted(report_dir.glob("*.pdf"))
    if settings.REPORT_YEARS:
        pdfs = [p for p in pdfs if _year_from_name(p.stem) in settings.REPORT_YEARS]
    results = []
    for p in pdfs:
        year = _year_from_name(p.stem)
        expected = dict(MARKET_EXPECTED.get(year, {}))
        expected["_source"] = MARKET_EXPECTED.get(year, {}).get("source", "")
        results.append(run_annual_report(p, trace, cpi_pct=CPI.get(year), expected=expected))

    trace_path = trace.save(settings.LOGS_DIR)

    # 汇总输出
    out_dir = settings.OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    consolidated = {
        "schema_version": 1,
        "run_id": run_id,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "reports": results,
        "trace_path": str(trace_path),
    }
    cons_path = out_dir / "consolidated.json"
    cons_path.write_text(json.dumps(consolidated, ensure_ascii=False, indent=2), encoding="utf-8")

    benchmark_path = out_dir / "risk_model_benchmark.json"
    benchmark = run_project_risk_benchmark(cons_path, benchmark_path)
    trace.log(
        "model_benchmark",
        status=benchmark.status,
        sample_count=benchmark.sample_count,
        promotion_allowed=benchmark.promotion.allowed,
        output=str(benchmark_path),
    )

    summary_path = out_dir / "summary.md"
    summary_path.write_text(_to_markdown(consolidated), encoding="utf-8")
    trace.log(
        "run_all_end",
        reports=len(results),
        trace_path=str(trace_path),
        consolidated=str(cons_path),
        model_benchmark=str(benchmark_path),
    )
    trace.save(settings.LOGS_DIR)

    return consolidated


def _fmt(v, unit="元"):
    if v is None:
        return "-"
    if abs(v) >= 1e8:
        return f"{v / 1e8:.2f} 亿{unit}"
    if abs(v) >= 1e4:
        return f"{v / 1e4:.2f} 万{unit}"
    return f"{v} {unit}"


def _to_markdown(consolidated: dict) -> str:
    lines = [
        "# 核心引擎输出摘要",
        "",
        f"> run_id: `{consolidated['run_id']}`　|　生成: {consolidated['generated_at']}",
        "",
        "| 年份 | 营业收入 | 同比 | 归母净利 | 同比 | 扣非净利 | 经营现金流 | 达预期 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in consolidated["reports"]:
        f = r["headline_fields"]
        c = r["calc"]

        def g(key, value, current_calc=c):
            return current_calc.get(key, {}).get(value)

        lines.append(
            f"| {r['year']} | {_fmt(f.get('revenue', {}).get('value'))} "
            f"| {g('revenue', 'yoy_pct')}% | {_fmt(f.get('net_profit_attr', {}).get('value'))} "
            f"| {g('net_profit_attr', 'yoy_pct')}% | {_fmt(f.get('net_profit_deducted', {}).get('value'))} "
            f"| {_fmt(f.get('op_cash_flow', {}).get('value'))} "
            f"| {c.get('net_profit_attr', {}).get('beat', {}).get('verdict', '-')} |"
        )
    lines += ["", "## 分部构成（最新年）"]
    if consolidated["reports"]:
        segs = consolidated["reports"][-1]["segments"]
        lines.append("")
        for s in segs:
            yoy = f"同比 {s['yoy_pct']}%" if s.get("yoy_pct") is not None else "同比 待补"
            lines.append(
                f"- [{s['type']}] {s['name']}: {_fmt(s['revenue'])} "
                f"({s['pct_2025']}% of 营收, {yoy})"
            )
    lines += ["", "## 溯源", f"- 日志: `{consolidated['trace_path']}`"]
    return "\n".join(lines)


if __name__ == "__main__":
    c = run_all()
    print(json.dumps(c, ensure_ascii=False, indent=2)[:2000])
    print("\n...\n")
    print(f"溯源日志: {c['trace_path']}")
