"""Fixed LangGraph workflow for evidence-backed rating credibility checks."""

from __future__ import annotations

import operator
from decimal import Decimal
from typing import Annotated, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph

from agent.calc_tools import forecast_error_rate
from agent.rating_credibility import (
    AssessmentSignal,
    CoverageDimension,
    DimensionFinding,
    EvidenceStatus,
    ForecastAccuracySummary,
    RatingCredibilityAssessment,
    RatingCredibilityQuery,
    RatingEvidenceBundle,
    WorkflowStepRecord,
)
from agent.validator_agent import ValidatorAgent


class RatingFactSource(Protocol):
    """Seam required by the workflow; DuckDB and in-memory adapters may satisfy it."""

    def collect(self, query: RatingCredibilityQuery) -> RatingEvidenceBundle: ...


class _WorkflowState(TypedDict, total=False):
    query: RatingCredibilityQuery
    bundle: RatingEvidenceBundle
    rating: DimensionFinding
    holding: DimensionFinding
    business_involvement: DimensionFinding
    rating_history: DimensionFinding
    forecast_accuracy: ForecastAccuracySummary
    assumption_source: DimensionFinding
    workflow_trace: Annotated[list[WorkflowStepRecord], operator.add]
    assessment: RatingCredibilityAssessment


def _step(stage: str, status: str, detail: str) -> list[WorkflowStepRecord]:
    return [WorkflowStepRecord(stage=stage, status=status, detail=detail)]


def _coverage(bundle, dimension):
    return next((item for item in bundle.coverage if item.dimension == dimension), None)


def _finding(dimension, records, bundle, label):
    if records:
        return DimensionFinding(
            dimension=dimension,
            status=EvidenceStatus.PRESENT,
            reason=f"取得 {len(records)} 条{label}证据。",
            record_count=len(records),
            evidence=[item.evidence for item in records],
        )
    coverage = _coverage(bundle, dimension)
    if coverage is not None:
        return DimensionFinding(
            dimension=dimension,
            status=coverage.status,
            reason=coverage.scope,
            evidence=[coverage.evidence],
        )
    return DimensionFinding(
        dimension=dimension,
        status=EvidenceStatus.UNKNOWN,
        reason=f"没有足够材料核验{label}，不能推定为不存在。",
    )


class RatingCredibilityWorkflow:
    """Run every mandatory credibility dimension in a fixed, auditable order."""

    stages = (
        "resolve_entity",
        "rating",
        "holding",
        "business_involvement",
        "rating_history",
        "forecast_accuracy",
        "assumption_source",
        "assess",
        "validate",
    )

    def __init__(self, source: RatingFactSource) -> None:
        self.source = source
        builder = StateGraph(_WorkflowState)
        builder.add_node("resolve_entity", self._resolve_entity)
        builder.add_node("rating", self._rating)
        builder.add_node("holding", self._holding)
        builder.add_node("business_involvement", self._business)
        builder.add_node("rating_history", self._history)
        builder.add_node("forecast_accuracy", self._forecast)
        builder.add_node("assumption_source", self._assumption)
        builder.add_node("assess", self._assess)
        builder.add_node("validate", self._validate)
        builder.add_edge(START, "resolve_entity")
        for current, following in zip(self.stages, self.stages[1:], strict=False):
            builder.add_edge(current, following)
        builder.add_edge("validate", END)
        self.graph = builder.compile()

    def run(self, query: RatingCredibilityQuery) -> RatingCredibilityAssessment:
        """Return one complete or explicitly partial assessment; never skip a stage."""
        state = self.graph.invoke({"query": query, "workflow_trace": []})
        return RatingCredibilityAssessment.model_validate(state["assessment"])

    def _resolve_entity(self, state):
        bundle = self.source.collect(state["query"])
        resolved = bundle.entity_resolution_status == EvidenceStatus.PRESENT
        return {
            "bundle": bundle,
            "workflow_trace": _step(
                "resolve_entity",
                "completed" if resolved else EvidenceStatus.UNKNOWN,
                (
                    f"机构已消歧为 {bundle.institution.canonical_name}。"
                    if resolved
                    else f"无法将 {state['query'].institution_name} 消歧到受控机构主体。"
                ),
            ),
        }

    @staticmethod
    def _rating(state):
        finding = _finding(
            CoverageDimension.RATING,
            state["bundle"].ratings[:1],
            state["bundle"],
            "评级",
        )
        return {
            "rating": finding,
            "workflow_trace": _step("rating", finding.status, finding.reason),
        }

    @staticmethod
    def _holding(state):
        finding = _finding(
            CoverageDimension.HOLDING,
            state["bundle"].holdings,
            state["bundle"],
            "持股关系",
        )
        return {
            "holding": finding,
            "workflow_trace": _step("holding", finding.status, finding.reason),
        }

    @staticmethod
    def _business(state):
        finding = _finding(
            CoverageDimension.BUSINESS_INVOLVEMENT,
            state["bundle"].business_involvements,
            state["bundle"],
            "业务关系",
        )
        return {
            "business_involvement": finding,
            "workflow_trace": _step("business_involvement", finding.status, finding.reason),
        }

    @staticmethod
    def _history(state):
        history = state["bundle"].ratings[1:]
        finding = _finding(
            CoverageDimension.RATING_HISTORY,
            history,
            state["bundle"],
            "历史评级",
        )
        return {
            "rating_history": finding,
            "workflow_trace": _step("rating_history", finding.status, finding.reason),
        }

    @staticmethod
    def _forecast(state):
        records = state["bundle"].forecasts
        if len(records) >= 2:
            errors = [
                forecast_error_rate(item.forecast_value, item.actual_value) for item in records
            ]
            count = Decimal(len(errors))
            summary = ForecastAccuracySummary(
                status=EvidenceStatus.PRESENT,
                observations=len(errors),
                mean_signed_error=sum(errors, Decimal(0)) / count,
                mean_absolute_error=sum((abs(item) for item in errors), Decimal(0)) / count,
                evidence=[item.evidence for item in records],
            )
            detail = f"已用 {len(errors)} 期预测与实际值计算历史误差。"
        else:
            coverage = _coverage(state["bundle"], CoverageDimension.FORECAST_ACCURACY)
            status = coverage.status if coverage else EvidenceStatus.UNKNOWN
            summary = ForecastAccuracySummary(
                status=status,
                observations=len(records),
                evidence=[coverage.evidence] if coverage else [],
            )
            detail = "历史可比预测少于两期，无法判断系统性预测偏差。"
        return {
            "forecast_accuracy": summary,
            "workflow_trace": _step("forecast_accuracy", summary.status, detail),
        }

    @staticmethod
    def _assumption(state):
        finding = _finding(
            CoverageDimension.ASSUMPTION_SOURCE,
            state["bundle"].assumptions,
            state["bundle"],
            "估值假设来源",
        )
        return {
            "assumption_source": finding,
            "workflow_trace": _step("assumption_source", finding.status, finding.reason),
        }

    @staticmethod
    def _assess(state):
        holding = state["holding"]
        business = state["business_involvement"]
        association_evidence = RatingCredibilityWorkflow._association(holding, business)
        distortion_evidence = RatingCredibilityWorkflow._distortion(state["forecast_accuracy"])
        dimensions = [
            state["rating"],
            holding,
            business,
            state["rating_history"],
            state["forecast_accuracy"],
            state["assumption_source"],
        ]
        unresolved_dimensions = [
            item.dimension.value if isinstance(item, DimensionFinding) else "forecast_accuracy"
            for item in dimensions
            if item.status == EvidenceStatus.UNKNOWN
        ]
        unresolved = list(unresolved_dimensions)
        if state["bundle"].entity_resolution_status == EvidenceStatus.UNKNOWN:
            unresolved.insert(0, "entity_resolution")
        known_checks = len(dimensions) - len(unresolved_dimensions)
        if state["bundle"].entity_resolution_status == EvidenceStatus.PRESENT:
            known_checks += 1
        completeness = Decimal(known_checks) / Decimal(len(dimensions) + 1)
        requires_review = bool(unresolved) or (
            association_evidence.status == EvidenceStatus.PRESENT
            and distortion_evidence.status == EvidenceStatus.UNKNOWN
        )
        if association_evidence.status == EvidenceStatus.PRESENT:
            conclusion = (
                "已发现机构或关联主体与标的存在关联关系；关联关系不等于评级失真，"
                "仍需结合独立的历史预测偏差证据判断。"
            )
        elif association_evidence.status == EvidenceStatus.CONFIRMED_ABSENT:
            conclusion = "在已声明覆盖范围内未发现利益关联，但这不能单独证明评级可靠。"
        else:
            conclusion = "关联关系证据不足，不能据此判断评级是否可信。"
        assessment = RatingCredibilityAssessment(
            query=state["query"],
            institution=state["bundle"].institution,
            status="partial" if unresolved else "completed",
            rating=state["rating"],
            holding=holding,
            business_involvement=business,
            rating_history=state["rating_history"],
            forecast_accuracy=state["forecast_accuracy"],
            assumption_source=state["assumption_source"],
            association_evidence=association_evidence,
            distortion_evidence=distortion_evidence,
            evidence_completeness=completeness,
            unresolved_gaps=unresolved,
            requires_human_review=requires_review,
            conclusion=conclusion,
        )
        return {
            "assessment": assessment,
            "workflow_trace": _step("assess", "completed", "关联与失真证据已分别评估。"),
        }

    @staticmethod
    def _validate(state):
        assessment = state["assessment"].model_copy(deep=True)
        trace = [
            *state["workflow_trace"],
            *_step("validate", "completed", "固定节点与证据状态已核验。"),
        ]
        assessment.workflow_trace = trace
        report = ValidatorAgent().evaluate_rating_assessment(assessment)
        assessment.validator_passed = report.passed
        assessment.validation_issues = [item.message for item in report.issues]
        if not report.passed:
            assessment.status = "partial"
            assessment.requires_human_review = True
        return {"assessment": assessment, "workflow_trace": trace[-1:]}

    @staticmethod
    def _association(holding, business):
        evidence = [*holding.evidence, *business.evidence]
        present = [
            label
            for label, item in (("持股关系", holding), ("业务关系", business))
            if item.status == EvidenceStatus.PRESENT
        ]
        if present:
            return AssessmentSignal(
                status=EvidenceStatus.PRESENT, reasons=present, evidence=evidence
            )
        if all(item.status == EvidenceStatus.CONFIRMED_ABSENT for item in (holding, business)):
            return AssessmentSignal(
                status=EvidenceStatus.CONFIRMED_ABSENT,
                reasons=["持股与业务关系均在声明覆盖范围内核验为不存在。"],
                evidence=evidence,
            )
        return AssessmentSignal(
            status=EvidenceStatus.UNKNOWN,
            reasons=["持股或业务关系存在未解决证据缺口。"],
            evidence=evidence,
        )

    @staticmethod
    def _distortion(summary):
        if summary.status != EvidenceStatus.PRESENT or summary.mean_signed_error is None:
            return AssessmentSignal(
                status=EvidenceStatus.UNKNOWN,
                reasons=["历史预测样本不足，不能判断系统性偏差。"],
                evidence=summary.evidence,
            )
        if abs(summary.mean_signed_error) > Decimal("0.10"):
            return AssessmentSignal(
                status=EvidenceStatus.PRESENT,
                reasons=["历史预测平均方向性偏差超过10%。"],
                evidence=summary.evidence,
            )
        return AssessmentSignal(
            status=EvidenceStatus.CONFIRMED_ABSENT,
            reasons=["当前历史样本未显示超过10%的平均方向性偏差。"],
            evidence=summary.evidence,
        )


__all__ = ["RatingCredibilityWorkflow", "RatingFactSource"]
