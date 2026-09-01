"""Bounded plan → execute → verify → finish research-agent loop."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Callable, Protocol
from uuid import uuid4

from agent.evidence_verifier import EvidenceVerifier
from agent.observations import compact_tool_observation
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
from agent.tool_registry import ToolRegistry
from agent.task_router import route_research_task


def _decision_failure(exc: Exception) -> tuple[str, str]:
    """Map model-decision failures to stable, user-actionable categories."""
    if isinstance(exc, (ConnectionError, TimeoutError)) or type(exc).__name__ in {
        "ConnectTimeout",
        "ConnectionError",
        "ReadTimeout",
        "Timeout",
        "ChunkedEncodingError",
    }:
        return (
            "model_connection_error",
            "无法连接 DeepSeek API，请检查网络权限、防火墙或代理设置后重试。",
        )
    return (
        "decision_error",
        "模型返回内容不符合结构化决策契约，请查看模型调用记录。",
    )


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
    ) -> None:
        self.planner = planner
        self.tools = tools
        self.store = RunStore(runs_dir)
        self.verifier = verifier or EvidenceVerifier()
        self.skills = skills or []
        self.max_iterations = max_iterations
        self.max_turns = max_turns
        self.max_tool_calls = max_tool_calls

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
                model_calls=list(getattr(self.planner, "model_calls", [])),
                events=events,
                stop_reason="planner_error",
            )
            manifest_path = self.store.save(result)
            return result.model_copy(
                update={"manifest_path": str(manifest_path)}
            )
        plan = state["plan"]
        tool_results = state["tool_results"]
        claims = state["claims"]
        verification = state["verification"]
        tools_ok = all(item.status == "success" for item in tool_results)
        status = "completed" if tools_ok and verification.passed else "degraded"
        self._emit(
            events,
            RunEvent(
                kind="run_finished",
                stage="run",
                status="success" if status == "completed" else "stopped",
                detail={"stop_reason": status},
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
            verification=verification,
            skills=[getattr(skill, "version", skill) for skill in self.skills],
            model_calls=list(getattr(self.planner, "model_calls", [])),
            events=events,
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
        steps = []
        claims: list[Claim] = []
        verification = VerificationReport(passed=False)
        stop_reason = "turn_limit_reached"
        status = "degraded"
        all_tool_descriptions = self.tools.descriptions()
        route = route_research_task(
            task,
            [item["name"] for item in all_tool_descriptions],
        )
        visible_tools = self.tools.descriptions(route.visible_tools)
        active_skill_names = {"research-planner", "evidence-verifier"}
        if route.domain in {"valuation", "mixed"}:
            active_skill_names.add("dcf-valuation")
        if task.output_kind == "investment_memo":
            active_skill_names.add("memo-composer")
        active_skills = [
            skill
            for skill in self.skills
            if getattr(getattr(skill, "version", None), "name", None)
            in active_skill_names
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
                                    message=(
                                        "达到工具调用预算，建议人工复核或扩大预算。"
                                    ),
                                )
                            ],
                            checked_claims=len(claims),
                        )
                        break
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

                claims = decision.claims
                evidence = [
                    item
                    for result in tool_results
                    for item in result.evidence
                ]
                verification = self.verifier.verify(claims, evidence)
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
                verification = VerificationReport(
                    passed=False,
                    issues=[
                        VerificationIssue(
                            code="turn_limit_reached",
                            message="达到最大决策轮数，建议人工复核或扩大预算。",
                        )
                    ],
                    checked_claims=len(claims),
                )
        except Exception as exc:
            status = "failed"
            stop_reason, issue_message = _decision_failure(exc)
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
            execution_mode=self.planner.execution_mode,
            task=task,
            plan=plan,
            tool_results=tool_results,
            claims=claims,
            verification=verification,
            skills=[getattr(skill, "version", skill) for skill in active_skills],
            model_calls=list(getattr(self.planner, "model_calls", [])),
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
            verification = self.verifier.verify(claims, evidence)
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
