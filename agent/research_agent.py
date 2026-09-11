"""Bounded plan → execute → verify → finish research-agent loop."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from agent.claim_builder import claims_from_tool_summaries
from agent.evidence_verifier import EvidenceVerifier
from agent.fact_ledger import FactConflictError, FactLedger
from agent.fundamental_benchmark import (
    BenchmarkAssessment,
    BenchmarkDeclaration,
    BenchmarkStatus,
    FundamentalBenchmark,
)
from agent.observations import compact_tool_observation
from agent.orchestrator.planner import OrchestratorPlanner
from agent.run_store import RunStore
from agent.schemas import (
    AgentDecision,
    Claim,
    PlanStep,
    ResearchTask,
    RunEvent,
    RunResult,
    TaskPlan,
    ToolCall,
    ToolResult,
    VerificationIssue,
    VerificationReport,
)
from agent.task_router import route_research_task
from agent.tool_registry import ToolRegistry


def _decision_failure(exc: Exception) -> tuple[str, str]:
    """Map model-decision failures to stable, user-actionable categories."""
    gateway_category = getattr(exc, "category", None)
    gateway_messages = {
        "authentication": ("DeepSeek API Key 鉴权失败；请更新 config/.env 后重启前端。"),
        "configuration": ("未配置可用的 DeepSeek API Key；当前使用确定性离线工具链。"),
        "rate_limit": ("DeepSeek 当前限流；本次不继续长时间重试，已切换确定性工具链。"),
        "provider_unavailable": ("DeepSeek 服务暂时不可用；已切换确定性工具链，稍后可重新尝试。"),
        "circuit_open": ("模型网关因连续失败暂时熔断；已切换确定性工具链并等待自动恢复。"),
        "connection": ("DeepSeek 响应超时或连接中断；已切换确定性工具链。"),
    }
    if gateway_category in gateway_messages:
        return "model_connection_error", gateway_messages[gateway_category]
    if isinstance(exc, (ConnectionError, TimeoutError)) or type(exc).__name__ in {
        "ConnectTimeout",
        "ConnectionError",
        "ReadTimeout",
        "Timeout",
        "ChunkedEncodingError",
    }:
        return (
            "model_connection_error",
            "DeepSeek 响应超时或连接中断；已切换确定性工具链。",
        )
    return (
        "decision_error",
        "模型返回内容不符合结构化决策契约，请查看模型调用记录。",
    )


def _deterministic_tool_claims(tool_results: list[ToolResult]) -> list[Claim]:
    """Preserve auditable tool summaries when final model synthesis is unavailable."""
    return claims_from_tool_summaries(tool_results, id_prefix="tool-fallback")


def _publishable_claims(claims: list[Claim], verification: VerificationReport) -> list[Claim]:
    """Return only candidates explicitly released by the verifier."""
    allowed = set(verification.publishable_claim_ids)
    return [claim for claim in claims if claim.id in allowed]


def _model_calls(planner, verifier: EvidenceVerifier) -> list:
    """Collect solver and independent verifier calls without exposing prompts."""
    gate = getattr(verifier, "entailment_gate", None)
    return [
        *list(getattr(planner, "model_calls", [])),
        *list(getattr(gate, "model_calls", [])),
    ]


def _ledger_snapshot(
    tool_results: list[ToolResult],
    ledger: FactLedger | None = None,
) -> tuple[list, list[VerificationIssue]]:
    """Replay tool facts through the append-only ledger before persistence."""
    ledger = ledger or FactLedger()
    issues = []
    for tool_result in tool_results:
        for fact in tool_result.facts:
            try:
                ledger.append(fact)
            except FactConflictError as exc:
                issues.append(
                    VerificationIssue(
                        code="fact_ledger_conflict",
                        message=f"事实账本拒绝冲突写入：{exc}",
                    )
                )
    return list(ledger.all()), issues


class Planner(Protocol):
    execution_mode: str

    def plan(self, task: ResearchTask, tools: list[dict], skills: list) -> TaskPlan: ...

    def compose(
        self,
        task: ResearchTask,
        plan: TaskPlan,
        tool_results: list[ToolResult],
        skills: list,
    ) -> list[Claim]: ...


class ResearchAgent:
    """Small coordinator; domain calculations remain inside allowlisted tools."""

    def __init__(
        self,
        planner: Planner,
        tools: ToolRegistry,
        runs_dir: Path,
        verifier: EvidenceVerifier | None = None,
        skills: list | None = None,
        max_iterations: int = 2,
        max_turns: int = 6,
        max_tool_calls: int = 4,
        orchestrator: OrchestratorPlanner | None = None,
        benchmark: FundamentalBenchmark | None = None,
        fact_ledger_path: Path | None = None,
    ) -> None:
        self.planner = planner
        self.tools = tools
        self.store = RunStore(runs_dir)
        self.verifier = verifier or EvidenceVerifier(
            require_fact_ledger=True,
            require_entailment=True,
        )
        self.skills = skills or []
        self.max_iterations = max_iterations
        self.max_turns = max_turns
        self.max_tool_calls = max_tool_calls
        self.orchestrator = orchestrator
        self.benchmark = benchmark
        self.fact_ledger = FactLedger(fact_ledger_path or Path(runs_dir) / "fact_ledger.v1.jsonl")

    def run(
        self,
        task: ResearchTask,
        on_event: Callable[[RunEvent], None] | None = None,
    ) -> RunResult:
        run_id = f"{datetime.now():%Y%m%d_%H%M%S}_{uuid4().hex[:8]}"
        events: list[RunEvent] = []
        self._emit(
            events,
            RunEvent(
                kind="run_started",
                stage="run",
                status="started",
                detail={"question": task.question},
            ),
            on_event,
        )
        if callable(getattr(self.planner, "decide", None)):
            return self._run_agentic_loop(task, run_id, events, on_event)
        try:
            state = self._run_legacy_workflow(task, events, on_event)
        except Exception as exc:
            self._emit(
                events,
                RunEvent(
                    kind="error",
                    stage="plan_or_execute",
                    status="failed",
                    detail={
                        "error_type": type(exc).__name__,
                        "message": str(exc),
                    },
                ),
                on_event,
            )
            result = RunResult(
                run_id=run_id,
                status="failed",
                execution_mode=self.planner.execution_mode,
                task=task,
                plan=None,
                tool_results=[],
                claims=[],
                verification=VerificationReport(
                    passed=False,
                    issues=[
                        VerificationIssue(
                            code="planner_error",
                            message="规划或执行失败，未生成未经核验的研究结论。",
                        )
                    ],
                ),
                skills=[getattr(skill, "version", skill) for skill in self.skills],
                model_calls=_model_calls(self.planner, self.verifier),
                events=events,
                stop_reason="planner_error",
            )
            manifest_path = self.store.save(result)
            return result.model_copy(update={"manifest_path": str(manifest_path)})
        plan = state["plan"]
        tool_results = state["tool_results"]
        claims = state["claims"]
        verification = state["verification"]
        benchmark_assessment = None
        stop_reason = None
        if self.benchmark is not None:
            available_tools = [item["name"] for item in self.tools.descriptions()]
            route = route_research_task(task, available_tools)
            profile = self.benchmark.profile_for(route.domain)
            benchmark_assessment = self.benchmark.assess(
                profile,
                [
                    BenchmarkDeclaration(
                        dimension_id=item.id,
                        status=BenchmarkStatus.UNKNOWN,
                        reason="离线确定性演示未执行模型研究判断，保留为待补证维度。",
                    )
                    for item in profile.dimensions
                ],
                {evidence.id for result in tool_results for evidence in result.evidence},
            )
            verification = VerificationReport(
                passed=False,
                issues=[
                    *verification.issues,
                    VerificationIssue(
                        code="benchmark_unknown",
                        message="离线演示未完成基本面 Benchmark 判断，仅保留可复现工具结果。",
                    ),
                ],
                checked_claims=verification.checked_claims,
            )
            stop_reason = "benchmark_unknown"
            self._emit(
                events,
                RunEvent(
                    kind="benchmark",
                    stage="offline-demo",
                    status="failed",
                    detail=benchmark_assessment.model_dump(mode="json"),
                ),
                on_event,
            )
        tools_ok = all(item.status == "success" for item in tool_results)
        status = "completed" if tools_ok and verification.passed else "degraded"
        self._emit(
            events,
            RunEvent(
                kind="run_finished",
                stage="run",
                status="success" if status == "completed" else "stopped",
                detail={"stop_reason": stop_reason or status},
            ),
            on_event,
        )
        result = RunResult(
            run_id=run_id,
            status=status,
            execution_mode=self.planner.execution_mode,
            task=task,
            plan=plan,
            tool_results=tool_results,
            claims=claims,
            publishable_claims=_publishable_claims(claims, verification),
            fact_ledger=_ledger_snapshot(tool_results, self.fact_ledger)[0],
            verification=verification,
            benchmark=benchmark_assessment,
            skills=[getattr(skill, "version", skill) for skill in self.skills],
            model_calls=_model_calls(self.planner, self.verifier),
            events=events,
            stop_reason=stop_reason,
        )
        manifest_path = self.store.save(result)
        return result.model_copy(update={"manifest_path": str(manifest_path)})

    def _run_agentic_loop(
        self,
        task: ResearchTask,
        run_id: str,
        events: list[RunEvent],
        on_event: Callable[[RunEvent], None] | None = None,
    ) -> RunResult:
        observations: list[dict] = []
        tool_results: list[ToolResult] = []
        successful_call_signatures: set[str] = set()
        steps = []
        claims: list[Claim] = []
        verification = VerificationReport(passed=False)
        benchmark_assessment: BenchmarkAssessment | None = None
        stop_reason = "turn_limit_reached"
        status = "degraded"
        execution_mode = self.planner.execution_mode
        all_tool_descriptions = self.tools.descriptions()
        available_tool_names = [item["name"] for item in all_tool_descriptions]
        planned_task = None
        if self.orchestrator is not None:
            try:
                planned_task = self.orchestrator.plan_question(task.question)
            except Exception:
                # A structured-parser outage must not prevent deterministic
                # harness routing or produce an unhandled frontend failure.
                planned_task = None
        route = route_research_task(
            task,
            available_tool_names,
            planned_task=planned_task,
        )
        visible_tools = self.tools.descriptions(route.visible_tools)
        benchmark_profile = (
            self.benchmark.profile_for(route.domain) if self.benchmark is not None else None
        )
        if benchmark_profile is not None:
            observations.append(
                {
                    "type": "benchmark_contract",
                    "profile": benchmark_profile.model_dump(mode="json"),
                    "instruction": (
                        "最终决定必须逐项提交 benchmark_declarations。"
                        "顺序不限；所有维度进入终态后才允许自主延伸。"
                    ),
                }
            )
        active_skill_names = {"research-planner", "evidence-verifier"}
        if route.domain in {"valuation", "mixed"}:
            active_skill_names.add("dcf-valuation")
        if task.output_kind == "investment_memo":
            active_skill_names.add("memo-composer")
        active_skills = [
            skill
            for skill in self.skills
            if getattr(getattr(skill, "version", None), "name", None) in active_skill_names
        ]
        self._emit(
            events,
            RunEvent(
                kind="route",
                stage="route",
                status="success",
                detail=route.model_dump(mode="json"),
            ),
            on_event,
        )
        try:
            for turn in range(1, self.max_turns + 1):
                decision = AgentDecision.model_validate(
                    self.planner.decide(
                        task,
                        list(observations),
                        visible_tools,
                        active_skills,
                    )
                )
                self._emit(
                    events,
                    RunEvent(
                        kind="plan",
                        stage=f"turn-{turn}",
                        status="success",
                        detail=decision.model_dump(mode="json"),
                    ),
                    on_event,
                )
                if decision.kind == "tool":
                    if len(tool_results) >= self.max_tool_calls:
                        stop_reason = "tool_call_limit_reached"
                        verification = VerificationReport(
                            passed=False,
                            issues=[
                                VerificationIssue(
                                    code=stop_reason,
                                    message=("达到工具调用预算，建议人工复核或扩大预算。"),
                                )
                            ],
                            checked_claims=len(claims),
                        )
                        break
                    call_signature = json.dumps(
                        {
                            "tool": decision.tool,
                            "arguments": decision.arguments,
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    )
                    if call_signature in successful_call_signatures:
                        duplicate = {
                            "type": "duplicate_tool_call",
                            "tool": decision.tool,
                            "arguments": decision.arguments,
                            "message": (
                                "相同工具与参数已经成功执行；请复用已有观察形成结论，"
                                "或选择能补充新证据的不同调用。"
                            ),
                        }
                        observations.append(duplicate)
                        self._emit(
                            events,
                            RunEvent(
                                kind="tool_result",
                                stage=f"turn-{turn}-duplicate",
                                status="rejected",
                                detail=duplicate,
                            ),
                            on_event,
                        )
                        continue
                    step_id = f"step-{len(steps) + 1}"
                    step = PlanStep(
                        id=step_id,
                        tool=decision.tool or "",
                        purpose=decision.purpose,
                        arguments=decision.arguments,
                        depends_on=[steps[-1].id] if steps else [],
                    )
                    steps.append(step)
                    call = ToolCall(
                        step_id=step_id,
                        tool=step.tool,
                        arguments=step.arguments,
                    )
                    self._emit(
                        events,
                        RunEvent(
                            kind="tool_call",
                            stage=step_id,
                            status="started",
                            detail=call.model_dump(mode="json"),
                        ),
                        on_event,
                    )
                    tool_result = self.tools.execute(call)
                    tool_results.append(tool_result)
                    if tool_result.status == "success":
                        successful_call_signatures.add(call_signature)
                    observation = compact_tool_observation(tool_result)
                    observations.append(observation)
                    self._emit(
                        events,
                        RunEvent(
                            kind="tool_result",
                            stage=step_id,
                            status=tool_result.status,
                            detail=observation,
                        ),
                        on_event,
                    )
                    continue

                used_deterministic_final = not decision.claims and bool(tool_results)
                if callable(getattr(self.planner, "compose_final", None)) and tool_results:
                    claims = self.planner.compose_final(task, tool_results, active_skills)
                else:
                    claims = decision.claims or _deterministic_tool_claims(tool_results)
                evidence = [item for result in tool_results for item in result.evidence]
                facts = [item for result in tool_results for item in result.facts]
                verification = self.verifier.verify(claims, evidence, facts)
                _ledger, ledger_issues = _ledger_snapshot(tool_results, self.fact_ledger)
                if ledger_issues:
                    verification = VerificationReport(
                        passed=False,
                        issues=[*verification.issues, *ledger_issues],
                        checked_claims=verification.checked_claims,
                        entailment_verdicts=verification.entailment_verdicts,
                    )
                if self.benchmark is not None and benchmark_profile is not None:
                    benchmark_assessment = self.benchmark.assess(
                        benchmark_profile,
                        decision.benchmark_declarations,
                        {item.id for item in evidence},
                    )
                    benchmark_issues = []
                    if benchmark_assessment.unchecked_dimensions:
                        benchmark_issues.append(
                            VerificationIssue(
                                code="benchmark_incomplete",
                                message=(
                                    "基本面必考维度尚未逐项考虑："
                                    + "、".join(benchmark_assessment.unchecked_dimensions)
                                ),
                            )
                        )
                    if (
                        benchmark_assessment.unsupported_dimensions
                        or benchmark_assessment.invalid_evidence_ids
                        or benchmark_assessment.duplicate_dimensions
                        or benchmark_assessment.unexpected_dimensions
                    ):
                        benchmark_issues.append(
                            VerificationIssue(
                                code="benchmark_evidence_gap",
                                message="部分必考维度缺少有效证据绑定或声明不符合契约。",
                            )
                        )
                    if benchmark_assessment.unknown_dimensions:
                        benchmark_issues.append(
                            VerificationIssue(
                                code="benchmark_unknown",
                                message=(
                                    "以下维度已考虑但证据不足："
                                    + "、".join(benchmark_assessment.unknown_dimensions)
                                ),
                            )
                        )
                    if benchmark_issues:
                        verification = VerificationReport(
                            passed=False,
                            issues=[*verification.issues, *benchmark_issues],
                            checked_claims=verification.checked_claims,
                        )
                    self._emit(
                        events,
                        RunEvent(
                            kind="benchmark",
                            stage=f"turn-{turn}",
                            status=(
                                "success"
                                if benchmark_assessment.full_conclusion_allowed
                                else "failed"
                            ),
                            detail=benchmark_assessment.model_dump(mode="json"),
                        ),
                        on_event,
                    )
                self._emit(
                    events,
                    RunEvent(
                        kind="verification",
                        stage=f"turn-{turn}",
                        status=("success" if verification.passed else "failed"),
                        detail=verification.model_dump(mode="json"),
                    ),
                    on_event,
                )
                if verification.passed:
                    if used_deterministic_final:
                        status = "degraded"
                        stop_reason = "empty_final_deterministic_fallback"
                    else:
                        status = "completed"
                        stop_reason = "completed"
                    break
                observations.append(
                    {
                        "type": "verification_feedback",
                        "verification": verification.model_dump(mode="json"),
                    }
                )
            else:
                benchmark_incomplete = (
                    benchmark_assessment is not None
                    and not benchmark_assessment.full_conclusion_allowed
                )
                stop_reason = (
                    "benchmark_incomplete" if benchmark_incomplete else "turn_limit_reached"
                )
                verification = VerificationReport(
                    passed=False,
                    issues=[
                        *verification.issues,
                        VerificationIssue(
                            code=stop_reason,
                            message=(
                                "基本面必考维度尚未完成，结果仅可部分使用。"
                                if benchmark_incomplete
                                else "达到最大决策轮数，建议人工复核或扩大预算。"
                            ),
                        ),
                    ],
                    checked_claims=len(claims),
                    entailment_verdicts=verification.entailment_verdicts,
                )
        except Exception as exc:
            stop_reason, issue_message = _decision_failure(exc)
            if stop_reason == "model_connection_error" and not tool_results:
                from agent.planners import OfflineDemoPlanner

                offline = OfflineDemoPlanner()
                recovery_plan = offline.plan(task, visible_tools, active_skills)
                steps = list(recovery_plan.steps)
                self._emit(
                    events,
                    RunEvent(
                        kind="plan",
                        stage="offline-recovery",
                        status="success",
                        detail={
                            **recovery_plan.model_dump(mode="json"),
                            "reason": "model_connection_error",
                        },
                    ),
                    on_event,
                )
                for step in steps:
                    call = ToolCall(
                        step_id=step.id,
                        tool=step.tool,
                        arguments=step.arguments,
                    )
                    self._emit(
                        events,
                        RunEvent(
                            kind="tool_call",
                            stage=step.id,
                            status="started",
                            detail={
                                **call.model_dump(mode="json"),
                                "purpose": step.purpose,
                                "recovery_mode": "deterministic",
                            },
                        ),
                        on_event,
                    )
                    tool_result = self.tools.execute(call)
                    tool_results.append(tool_result)
                    self._emit(
                        events,
                        RunEvent(
                            kind="tool_result",
                            stage=step.id,
                            status=tool_result.status,
                            detail=compact_tool_observation(tool_result),
                        ),
                        on_event,
                    )
                execution_mode = "llm_core_fallback"
            fallback_claims = (
                _deterministic_tool_claims(tool_results)
                if stop_reason == "model_connection_error"
                else []
            )
            if fallback_claims:
                claims = fallback_claims
                status = "degraded"
                issue_message += " 已自动切换至确定性工具链，并保留可追溯的部分结论。"
            else:
                status = "failed"
            verification = VerificationReport(
                passed=False,
                issues=[
                    VerificationIssue(
                        code=stop_reason,
                        message=issue_message,
                    )
                ],
                checked_claims=len(claims),
            )
            self._emit(
                events,
                RunEvent(
                    kind="error",
                    stage="agentic_loop",
                    status="failed",
                    detail={
                        "error_type": type(exc).__name__,
                        "message": str(exc),
                        "fallback_claims": len(fallback_claims),
                    },
                ),
                on_event,
            )
        self._emit(
            events,
            RunEvent(
                kind="run_finished",
                stage="run",
                status="success" if status == "completed" else "stopped",
                detail={"stop_reason": stop_reason},
            ),
            on_event,
        )
        plan = TaskPlan(
            objective=task.question,
            success_criteria=["结论通过证据与计算契约"],
            steps=steps,
        )
        result = RunResult(
            run_id=run_id,
            status=status,
            execution_mode=execution_mode,
            task=task,
            plan=plan,
            tool_results=tool_results,
            claims=claims,
            publishable_claims=_publishable_claims(claims, verification),
            fact_ledger=_ledger_snapshot(tool_results, self.fact_ledger)[0],
            verification=verification,
            benchmark=benchmark_assessment,
            skills=[getattr(skill, "version", skill) for skill in active_skills],
            model_calls=_model_calls(self.planner, self.verifier),
            events=events,
            stop_reason=stop_reason,
        )
        manifest_path = self.store.save(result)
        return result.model_copy(update={"manifest_path": str(manifest_path)})

    @staticmethod
    def _emit(
        events: list[RunEvent],
        event: RunEvent,
        callback: Callable[[RunEvent], None] | None,
    ) -> None:
        events.append(event)
        if callback is not None:
            callback(event)

    def _run_legacy_workflow(
        self,
        task: ResearchTask,
        events: list[RunEvent],
        on_event: Callable[[RunEvent], None] | None,
    ) -> dict:
        """Run the compatibility planner without a second orchestration engine."""
        iteration = 1
        plan = self.planner.plan(task, self.tools.descriptions(), self.skills)
        self._emit(
            events,
            RunEvent(
                kind="plan",
                stage="plan",
                status="success",
                detail=plan.model_dump(mode="json"),
            ),
            on_event,
        )
        while True:
            tool_results = []
            for step in plan.steps:
                call = ToolCall(
                    step_id=step.id,
                    tool=step.tool,
                    arguments=step.arguments,
                )
                self._emit(
                    events,
                    RunEvent(
                        kind="tool_call",
                        stage=step.id,
                        status="started",
                        detail={
                            **call.model_dump(mode="json"),
                            "purpose": step.purpose,
                        },
                    ),
                    on_event,
                )
                tool_result = self.tools.execute(call)
                tool_results.append(tool_result)
                self._emit(
                    events,
                    RunEvent(
                        kind="tool_result",
                        stage=step.id,
                        status=tool_result.status,
                        detail=compact_tool_observation(tool_result),
                    ),
                    on_event,
                )
            claims = self.planner.compose(task, plan, tool_results, self.skills)
            evidence = [item for result in tool_results for item in result.evidence]
            facts = [item for result in tool_results for item in result.facts]
            verification = self.verifier.verify(claims, evidence, facts)
            _ledger, ledger_issues = _ledger_snapshot(tool_results, self.fact_ledger)
            if ledger_issues:
                verification = VerificationReport(
                    passed=False,
                    issues=[*verification.issues, *ledger_issues],
                    checked_claims=verification.checked_claims,
                    entailment_verdicts=verification.entailment_verdicts,
                )
            self._emit(
                events,
                RunEvent(
                    kind="verification",
                    stage=f"iteration-{iteration}",
                    status="success" if verification.passed else "failed",
                    detail=verification.model_dump(mode="json"),
                ),
                on_event,
            )
            tools_ok = all(item.status == "success" for item in tool_results)
            can_replan = callable(getattr(self.planner, "replan", None))
            if verification.passed and tools_ok:
                break
            if not can_replan or iteration >= self.max_iterations:
                break
            plan = self.planner.replan(
                task,
                plan,
                tool_results,
                verification,
                self.tools.descriptions(),
                self.skills,
            )
            iteration += 1
        return {
            "plan": plan,
            "tool_results": tool_results,
            "claims": claims,
            "verification": verification,
            "iteration": iteration,
        }
