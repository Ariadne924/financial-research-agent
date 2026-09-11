"""Repeatable live-model reliability probes for the research-agent gateway.

The probe questions contain only public-company research requests.  The output is
structured so a run can be compared across cloud and local model adapters without
changing the research-agent harness.
"""

from __future__ import annotations

import json
import math
import time
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

DEFAULT_QUESTIONS = (
    "云南锗业2025年营收同比是多少？",
    "云南锗业的DCF估值有哪些关键假设？",
    "券商买入评级能不能完全相信，存在哪些来源风险？",
    "出口管制如何传导到云南锗业估值？",
    "云南锗业股东质押有什么风险？",
)


class ProbeOutcome(BaseModel):
    """One end-to-end probe result; ``duration_ms`` is wall-clock latency."""

    question: str
    status: Literal["completed", "degraded", "failed"]
    duration_ms: int = Field(ge=0)
    stop_reason: str | None = None
    route: str | None = None
    model_call_count: int = Field(default=0, ge=0)
    model_duration_ms: int = Field(default=0, ge=0)
    successful_tools: list[str] = Field(default_factory=list)
    error_type: str | None = None
    error: str | None = None


class ReliabilityReport(BaseModel):
    """Aggregate gateway reliability and the explicit local-adapter decision gate."""

    total: int
    success_count: int
    success_rate: float
    p50_ms: int
    p95_ms: int
    success_threshold: float
    p95_threshold_ms: int
    recommend_local_adapter: bool
    reasons: list[str] = Field(default_factory=list)
    failure_categories: dict[str, int] = Field(default_factory=dict)
    outcomes: list[ProbeOutcome] = Field(default_factory=list)


def _nearest_rank(values: Sequence[int], percentile: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    rank = max(1, math.ceil(percentile * len(ordered)))
    return ordered[rank - 1]


def summarize_outcomes(
    outcomes: Sequence[ProbeOutcome],
    *,
    success_threshold: float = 0.98,
    p95_threshold_ms: int = 30000,
) -> ReliabilityReport:
    """Summarize probes and decide whether a local adapter pilot is warranted.

    A probe counts as successful only when the full agent result is ``completed``;
    deterministic fallback remains useful to users but is not hidden as a healthy
    model connection.  The gate fires when success is below ``success_threshold``
    or P95 latency exceeds ``p95_threshold_ms``.
    """

    total = len(outcomes)
    success_count = sum(item.status == "completed" for item in outcomes)
    success_rate = success_count / total if total else 0.0
    durations = [item.duration_ms for item in outcomes]
    p50_ms = _nearest_rank(durations, 0.50)
    p95_ms = _nearest_rank(durations, 0.95)
    reasons = []
    if success_rate < success_threshold:
        reasons.append(f"端到端成功率 {success_rate:.1%} 低于门槛 {success_threshold:.1%}。")
    if p95_ms > p95_threshold_ms:
        reasons.append(f"P95 {p95_ms}ms 高于门槛 {p95_threshold_ms}ms。")
    if not reasons:
        reasons.append("本轮连接成功率与延迟均通过门槛；暂不因稳定性迁移模型。")
    failures = Counter(
        item.stop_reason or item.error_type or item.status
        for item in outcomes
        if item.status != "completed"
    )
    return ReliabilityReport(
        total=total,
        success_count=success_count,
        success_rate=success_rate,
        p50_ms=p50_ms,
        p95_ms=p95_ms,
        success_threshold=success_threshold,
        p95_threshold_ms=p95_threshold_ms,
        recommend_local_adapter=success_rate < success_threshold or p95_ms > p95_threshold_ms,
        reasons=reasons,
        failure_categories=dict(failures),
        outcomes=list(outcomes),
    )


def _route_from_result(result: Any) -> str | None:
    for event in getattr(result, "events", []):
        if getattr(event, "kind", None) != "route":
            continue
        detail = getattr(event, "detail", {})
        return detail.get("domain") or detail.get("route")
    return None


def run_reliability_suite(
    questions: Sequence[str],
    runner: Callable[[str], Any],
    *,
    success_threshold: float = 0.98,
    p95_threshold_ms: int = 30000,
) -> ReliabilityReport:
    """Run public test questions and return a non-throwing reliability report.

    ``runner`` receives one natural-language question and returns a RunResult-like
    object.  Exceptions become failed probes instead of aborting the remaining
    suite, which keeps connection failures measurable.
    """

    outcomes = []
    for question in questions:
        started = time.perf_counter()
        try:
            result = runner(question)
            elapsed_ms = round((time.perf_counter() - started) * 1000)
            model_calls = list(getattr(result, "model_calls", []))
            tool_results = list(getattr(result, "tool_results", []))
            outcomes.append(
                ProbeOutcome(
                    question=question,
                    status=result.status,
                    duration_ms=elapsed_ms,
                    stop_reason=getattr(result, "stop_reason", None),
                    route=_route_from_result(result),
                    model_call_count=len(model_calls),
                    model_duration_ms=sum(getattr(call, "duration_ms", 0) for call in model_calls),
                    successful_tools=[
                        item.tool
                        for item in tool_results
                        if getattr(item, "status", None) == "success"
                    ],
                )
            )
        except Exception as exc:  # noqa: BLE001 - benchmark must record every failure
            outcomes.append(
                ProbeOutcome(
                    question=question,
                    status="failed",
                    duration_ms=round((time.perf_counter() - started) * 1000),
                    stop_reason="runner_exception",
                    error_type=type(exc).__name__,
                    error=str(exc),
                )
            )
    return summarize_outcomes(
        outcomes,
        success_threshold=success_threshold,
        p95_threshold_ms=p95_threshold_ms,
    )


def main() -> int:
    """Run the default live suite and persist a timestamp-free latest report."""

    from agent.factory import build_research_agent
    from agent.schemas import ResearchTask
    from config import settings

    if not settings.has_llm():
        print("[错误] 未配置 DeepSeek API Key，无法执行实网模型可靠性基准。")
        return 2

    def runner(question: str):
        return build_research_agent().run(ResearchTask(question=question))

    report = run_reliability_suite(DEFAULT_QUESTIONS, runner)
    output_path = Path(settings.LOGS_DIR) / "output" / "model_gateway_reliability.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        f"[完成] {report.success_count}/{report.total} completed；"
        f"P50={report.p50_ms}ms，P95={report.p95_ms}ms；"
        f"本地适配器试点={'建议' if report.recommend_local_adapter else '暂缓'}。"
    )
    print(f"[产物] {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
