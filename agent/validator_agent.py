"""Deterministic numeric validator for structured multi-agent handoffs."""

from __future__ import annotations

import re
from collections.abc import Callable
from numbers import Number
from typing import Any, Literal

from pydantic import BaseModel, Field

from agent.agent_protocol import (
    AgentResult,
    AgentTask,
    BaseAgent,
    ReasoningScenario,
    SelfVerificationItem,
)
from agent.numeric_match import NumericMatchStatus, match_numeric


class NumericComparison(BaseModel):
    """One actual/reference pair identified by its structured field name."""

    field: str = Field(min_length=1)
    actual: str = Field(min_length=1)
    reference: str = Field(min_length=1)


class EvaluationIssue(BaseModel):
    """One actionable failure returned to the upstream agent."""

    code: str
    message: str
    answer_path: str | None = None


class EvaluationReport(BaseModel):
    """Deterministic result of all applicable validator gates."""

    passed: bool
    issues: list[EvaluationIssue] = Field(default_factory=list)
    checks_run: int = 0


class RevisionProposal(BaseModel):
    """A revised result plus a human-readable explanation of the change."""

    result: AgentResult
    changes: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1)


class RevisionRound(BaseModel):
    """Full before/after history for one optimizer iteration."""

    round_number: int = Field(ge=1)
    before: AgentResult
    issues: list[EvaluationIssue]
    after: AgentResult
    changes: list[str]
    reason: str


class OptimizationOutcome(BaseModel):
    """Bounded evaluator-optimizer outcome used by reports and evaluation."""

    status: Literal["passed", "需人工复核"]
    result: AgentResult
    initial_report: EvaluationReport
    final_report: EvaluationReport
    rounds: list[RevisionRound] = Field(default_factory=list)


RevisionFunction = Callable[[AgentResult, list[EvaluationIssue], int], RevisionProposal]


def _answer_value(answer: dict[str, Any], path: str) -> Any:
    current: Any = answer
    for token in path.split("."):
        if not isinstance(current, dict) or token not in current:
            raise KeyError(path)
        current = current[token]
    return current


def _numeric_paths(value: Any, prefix: str = "") -> set[str]:
    if isinstance(value, bool):
        return set()
    if isinstance(value, Number):
        return {prefix}
    if isinstance(value, dict):
        paths: set[str] = set()
        for key, item in value.items():
            child = f"{prefix}.{key}" if prefix else str(key)
            paths.update(_numeric_paths(item, child))
        return paths
    if isinstance(value, list):
        paths = set()
        for index, item in enumerate(value):
            paths.update(_numeric_paths(item, f"{prefix}[{index}]"))
        return paths
    return set()


class ValidatorAgent(BaseAgent):
    """Validate handoffs and drive a bounded evaluator-optimizer loop."""

    name = "validator_agent"

    def __init__(self, max_revision_rounds: int = 2) -> None:
        if max_revision_rounds < 0 or max_revision_rounds > 2:
            raise ValueError("max_revision_rounds must be between 0 and 2")
        self.max_revision_rounds = max_revision_rounds

    def declare_required_evidence(self, task: AgentTask) -> list[str]:
        return []

    def execute(self, task: AgentTask) -> AgentResult:
        raw_comparisons = task.constraints.get("comparisons")
        if not isinstance(raw_comparisons, list) or not raw_comparisons:
            raise ValueError("constraints.comparisons must be a non-empty list")
        comparisons = [NumericComparison.model_validate(item) for item in raw_comparisons]
        checks = []
        for comparison in comparisons:
            match = match_numeric(comparison.actual, comparison.reference)
            checks.append(
                {
                    "field": comparison.field,
                    "matched": match.matched,
                    "status": match.status.value,
                    "actual": comparison.actual,
                    "reference": comparison.reference,
                    "actual_base_value": str(match.actual.value),
                    "reference_base_value": str(match.reference.value),
                    "comparison_precision": (
                        None
                        if match.comparison_precision is None
                        else str(match.comparison_precision)
                    ),
                    "message": match.message,
                }
            )
        return AgentResult(
            task_id=task.task_id,
            agent_name=self.name,
            answer={
                "passed": all(check["matched"] for check in checks),
                "checks": checks,
            },
            reasoning_scenario=ReasoningScenario.BIVARIATE,
            evidence_used=list(task.context_refs),
            reconciliation_checks=[
                SelfVerificationItem(
                    question=(f"{check['field']} 是否在单位与披露精度容忍下勾稽？"),
                    passed=check["matched"],
                    reasoning=check["message"],
                )
                for check in checks
            ],
            narrative="数值由精度与单位感知的确定性匹配器核验。",
        )

    def evaluate(self, task: AgentTask, result: AgentResult) -> EvaluationReport:
        """Run calculation, numeric, citation, semantics, and boundary gates."""
        issues: list[EvaluationIssue] = []
        checks_run = 0

        numeric_paths = _numeric_paths(result.answer)
        covered_paths: set[str] = set()
        for calculation in result.calculations:
            if not calculation.function.startswith("agent.calc_tools."):
                continue
            try:
                calculated_answer = _answer_value(result.answer, calculation.answer_path)
            except KeyError:
                continue
            if calculated_answer == calculation.result:
                covered_paths.add(calculation.answer_path)
        for path in sorted(numeric_paths - covered_paths):
            checks_run += 1
            issues.append(
                EvaluationIssue(
                    code="missing_calculation_proof",
                    message="最终数值字段未绑定 calc_tools 确定性计算记录。",
                    answer_path=path,
                )
            )

        expected_values = task.constraints.get("expected_values", {})
        tolerance = float(task.constraints.get("tolerance", 0.0))
        for path, reference in expected_values.items():
            checks_run += 1
            try:
                actual = _answer_value(result.answer, path)
            except KeyError:
                issues.append(
                    EvaluationIssue(
                        code="missing_expected_field",
                        message=f"结果缺少标准字段 {path}。",
                        answer_path=path,
                    )
                )
                continue
            try:
                matched = match_numeric(str(actual), str(reference))
                within_tolerance = abs(float(actual) - float(reference)) <= tolerance
            except (TypeError, ValueError):
                matched = None
                within_tolerance = False
            unit_mismatch = (
                matched is not None and matched.status == NumericMatchStatus.UNIT_MISMATCH
            )
            if matched is None or unit_mismatch or (not matched.matched and not within_tolerance):
                issues.append(
                    EvaluationIssue(
                        code="numeric_mismatch",
                        message=(
                            f"{path} 与参考基准不一致：actual={actual}, reference={reference}。"
                        ),
                        answer_path=path,
                    )
                )

        checks_run += 1
        page_pattern = re.compile(r"(?:第\s*\d+\s*页|P\s*\d+)", re.I)
        if not result.evidence_used or not any(
            page_pattern.search(item.location) for item in result.evidence_used
        ):
            issues.append(
                EvaluationIssue(
                    code="missing_page_locator",
                    message="引用必须定位到具体文件和页码。",
                )
            )

        evidence_ids = {item.source_id for item in result.evidence_used}
        claims = result.answer.get("claims", [])
        for claim in claims if isinstance(claims, list) else []:
            checks_run += 1
            kind = claim.get("kind")
            claim_evidence = set(claim.get("evidence_ids") or [])
            text = str(claim.get("text", ""))
            subjective = any(token in text for token in ("优秀", "低估", "高估", "看好", "合理"))
            if kind == "fact" and subjective:
                issues.append(
                    EvaluationIssue(
                        code="claim_kind_confusion",
                        message="事实字段混入了未标注的主观判断。",
                    )
                )
            if kind == "opinion" and not claim.get("falsifier"):
                issues.append(
                    EvaluationIssue(
                        code="claim_kind_confusion",
                        message="观点缺少反向验证条件。",
                    )
                )
            if not claim_evidence or not claim_evidence.issubset(evidence_ids):
                issues.append(
                    EvaluationIssue(
                        code="evidence_boundary",
                        message="结论引用了未实际收集的证据或超出证据边界。",
                    )
                )

        if task.constraints.get("research_domain") == "估值建模":
            checks_run += 1
            assumptions = result.answer.get("assumptions")
            if not isinstance(assumptions, dict) or not assumptions:
                issues.append(
                    EvaluationIssue(
                        code="unsupported_assumption",
                        message="估值结果未披露有历史数据或公开来源支撑的假设。",
                    )
                )
            else:
                for name, assumption in assumptions.items():
                    if not isinstance(assumption, dict) or not (
                        assumption.get("historical_basis")
                        or assumption.get("source")
                        or assumption.get("high_uncertainty") is True
                    ):
                        issues.append(
                            EvaluationIssue(
                                code="unsupported_assumption",
                                message=f"估值假设 {name} 缺少历史依据或不确定性标记。",
                                answer_path=f"assumptions.{name}",
                            )
                        )

        return EvaluationReport(
            passed=not issues,
            issues=issues,
            checks_run=checks_run,
        )

    def evaluate_and_optimize(
        self,
        task: AgentTask,
        initial_result: AgentResult,
        revise: RevisionFunction,
    ) -> OptimizationOutcome:
        """Return concrete feedback to an upstream reviser for at most two rounds."""
        current = initial_result.model_copy(deep=True)
        initial_report = self.evaluate(task, current)
        report = initial_report
        rounds: list[RevisionRound] = []
        for round_number in range(1, self.max_revision_rounds + 1):
            if report.passed:
                break
            before = current.model_copy(deep=True)
            proposal = RevisionProposal.model_validate(
                revise(before.model_copy(deep=True), list(report.issues), round_number)
            )
            current = proposal.result.model_copy(deep=True)
            rounds.append(
                RevisionRound(
                    round_number=round_number,
                    before=before,
                    issues=list(report.issues),
                    after=current.model_copy(deep=True),
                    changes=list(proposal.changes),
                    reason=proposal.reason,
                )
            )
            report = self.evaluate(task, current)

        status: Literal["passed", "需人工复核"] = "passed" if report.passed else "需人工复核"
        if not report.passed:
            warning = "[纠错闭环] 两轮修正后仍未通过，建议人工复核。"
            if warning not in current.warnings:
                current.warnings.append(warning)
            if current.status == "success":
                current.status = "partial"
        return OptimizationOutcome(
            status=status,
            result=current,
            initial_report=initial_report,
            final_report=report,
            rounds=rounds,
        )

    def evaluate_rating_assessment(self, assessment) -> EvaluationReport:
        """Validate mandatory rating-credibility stages and explicit evidence gaps."""
        expected_stages = [
            "resolve_entity",
            "rating",
            "holding",
            "business_involvement",
            "rating_history",
            "forecast_accuracy",
            "assumption_source",
            "assess",
            "validate",
        ]
        issues: list[EvaluationIssue] = []
        actual_stages = [item.stage for item in assessment.workflow_trace]
        if actual_stages != expected_stages:
            issues.append(
                EvaluationIssue(
                    code="rating_workflow_incomplete",
                    message="评级可信度核验未按固定顺序完成全部必查节点。",
                )
            )
        if assessment.unresolved_gaps and not assessment.requires_human_review:
            issues.append(
                EvaluationIssue(
                    code="rating_gap_not_escalated",
                    message="评级核验证据存在缺口，但结果未标记人工复核。",
                )
            )
        if (
            assessment.association_evidence.status.value == "present"
            and "关联关系不等于评级失真" not in assessment.conclusion
        ):
            issues.append(
                EvaluationIssue(
                    code="association_distortion_confusion",
                    message="结论把机构关联关系错误等同于评级失真。",
                )
            )
        return EvaluationReport(
            passed=not issues,
            issues=issues,
            checks_run=3,
        )
