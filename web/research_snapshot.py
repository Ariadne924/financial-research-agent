"""Validated read model for the research workspace.

The UI depends on this interface instead of knowing individual pipeline files.
Optional analysis artifacts may be absent; the core financial artifact may not.
"""

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class SnapshotError(RuntimeError):
    """The research output cannot be presented safely."""


SUPPORTED_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class Readiness:
    missing: tuple[str, ...]

    @property
    def is_ready(self) -> bool:
        return not self.missing


@dataclass(frozen=True)
class ResearchSnapshot:
    run_id: str
    generated_at: str
    trace_path: Path | None
    reports: Mapping[int, dict[str, Any]]
    valuation: dict[str, Any] | None
    dcf: dict[str, Any] | None
    memo_markdown: str | None
    readiness: Readiness

    @property
    def latest_year(self) -> int:
        return max(self.reports)


def _read_json(path: Path, producer: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SnapshotError(f"缺少 {path.name}，请重新运行 {producer}。") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        logger.warning("Research artifact %s is unreadable (%s)", path.name, type(exc).__name__)
        raise SnapshotError(f"{path.name} 无法读取，请重新运行 {producer}。") from exc
    if not isinstance(value, dict):
        raise SnapshotError(f"{path.name} 顶层必须是对象，请重新运行 {producer}。")
    return value


def load_research_snapshot(output_dir: Path) -> ResearchSnapshot:
    output_dir = Path(output_dir)
    core = _read_json(output_dir / "consolidated.json", "python -m agent.pipeline")
    schema_version = core.get("schema_version", 1)
    if schema_version != SUPPORTED_SCHEMA_VERSION:
        raise SnapshotError(
            f"不支持研究快照 schema_version={schema_version}；"
            f"当前前端仅支持版本 {SUPPORTED_SCHEMA_VERSION}，请升级前端或重新生成快照。"
        )
    raw_reports = core.get("reports")
    if not isinstance(raw_reports, list) or not raw_reports:
        raise SnapshotError(
            "consolidated.json 没有有效年报结果，请重新运行 python -m agent.pipeline。"
        )

    reports: dict[int, dict[str, Any]] = {}
    try:
        for report in raw_reports:
            year = int(report["year"])
            reports[year] = report
    except (KeyError, TypeError, ValueError) as exc:
        raise SnapshotError("年报结果缺少年份字段，请重新运行 python -m agent.pipeline。") from exc

    missing = []
    valuation_path = output_dir / "valuation.json"
    valuation = None
    if valuation_path.exists():
        try:
            candidate = _read_json(valuation_path, "python -m computation.valuation")
            required = {"market", "history", "scenarios", "market_implied", "verdict"}
            if candidate.get("schema_version") != 2 or not required.issubset(candidate):
                raise SnapshotError(
                    "估值结果契约不完整，请重新运行 python -m computation.valuation。"
                )
            valuation = candidate
        except SnapshotError as exc:
            logger.warning("Optional valuation artifact degraded: %s", exc)
            missing.append("估值结果")
    else:
        missing.append("估值结果")

    dcf_path = output_dir / "dcf.json"
    dcf = None
    if dcf_path.exists():
        try:
            candidate = _read_json(dcf_path, "python -m computation.dcf")
            required = {"method", "status", "wacc", "scenarios", "sensitivity", "source_ledger"}
            if candidate.get("schema_version") != 1 or not required.issubset(candidate):
                raise SnapshotError("DCF 结果契约不完整，请重新运行 python -m computation.dcf。")
            dcf = candidate
        except SnapshotError as exc:
            logger.warning("Optional DCF artifact degraded: %s", exc)
            missing.append("DCF 估值")
    else:
        missing.append("DCF 估值")

    memo_path = output_dir / "memo.md"
    memo = None
    if memo_path.exists():
        try:
            memo = memo_path.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError) as exc:
            logger.warning("Research artifact memo.md is unreadable (%s)", type(exc).__name__)
            raise SnapshotError(
                "memo.md 无法读取，请重新运行 python -m computation.memo。"
            ) from exc
        if not memo:
            missing.append("投资备忘录")
            memo = None
    else:
        missing.append("投资备忘录")

    trace = core.get("trace_path")
    return ResearchSnapshot(
        run_id=str(core.get("run_id") or "未知"),
        generated_at=str(core.get("generated_at") or "未知"),
        trace_path=Path(trace) if trace else None,
        reports=reports,
        valuation=valuation,
        dcf=dcf,
        memo_markdown=memo,
        readiness=Readiness(tuple(missing)),
    )
