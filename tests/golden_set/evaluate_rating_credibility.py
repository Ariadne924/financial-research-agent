"""Offline end-to-end evaluation for the rating-credibility workflow."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field

from agent.default_tools import build_default_registry
from agent.orchestrator.planner import OrchestratorPlanner
from agent.schemas import ToolCall
from tests.golden_set.schema import RatingCredibilityGoldenSet


class RatingCredibilityRun(BaseModel):
    """Observable outcome for one natural-language paraphrase."""

    case_id: str
    question: str
    format_valid: bool
    actual_domain: str | None = None
    selected_tool: str | None = None
    tool_status: str | None = None
    assessment_status: str | None = None
    unresolved_gaps: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    workflow_complete: bool = False
    validator_passed: bool = False
    expected_outcome_matched: bool = False


class RatingCredibilityEvaluation(BaseModel):
    """Separate routing, workflow, evidence and gap-handling metrics."""

    total_questions: int
    format_success_rate: float
    route_accuracy: float
    tool_selection_accuracy: float
    workflow_completion_rate: float
    validator_pass_rate: float
    expected_outcome_accuracy: float
    citation_locator_rate: float
    explicit_gap_rate: float
    paraphrase_consistency: float
    runs: list[RatingCredibilityRun] = Field(default_factory=list)


def run_rating_credibility_evaluation(
    golden_set: RatingCredibilityGoldenSet,
    root: Path,
) -> RatingCredibilityEvaluation:
    """Run question -> route -> Tool -> LangGraph -> validator for every variant."""
    registry = build_default_registry(root / "logs" / "output", data_dir=root / "data")
    tool_names = [item["name"] for item in registry.descriptions()]
    planner = OrchestratorPlanner(tool_names)
    expected_stages = list(
        (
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
    )
    runs: list[RatingCredibilityRun] = []
    located_citations = 0
    total_citations = 0
    explicit_gap_checks: list[bool] = []
    case_consistency: list[bool] = []

    for case in golden_set.cases:
        outcomes = []
        for question in case.question_variants:
            planned = planner.plan_question(question)
            action = planner.next_action(planned, [])
            selected_tool = action.tool
            result = registry.execute(
                ToolCall(
                    step_id=f"rating-{len(runs) + 1}",
                    tool=selected_tool or "",
                    arguments=action.arguments,
                )
            )
            assessment = result.output.get("rating_credibility_assessment", {})
            gaps = list(assessment.get("unresolved_gaps", []))
            evidence_ids = [item.id for item in result.evidence]
            workflow_complete = [
                item.get("stage") for item in assessment.get("workflow_trace", [])
            ] == expected_stages
            evidence_matched = set(case.expected.required_evidence_ids).issubset(evidence_ids)
            expected_outcome_matched = (
                assessment.get("status") == case.expected.status
                and gaps == case.expected.unresolved_gaps
                and assessment.get("validator_passed") == case.expected.validator_passed
                and evidence_matched
            )
            total_citations += len(result.evidence)
            located_citations += sum(bool(item.locator) for item in result.evidence)
            if case.expected.status == "partial":
                explicit_gap_checks.append(bool(gaps))
            outcome = (
                planned.domain.value,
                selected_tool,
                assessment.get("status"),
                tuple(gaps),
            )
            outcomes.append(outcome)
            runs.append(
                RatingCredibilityRun(
                    case_id=case.id,
                    question=question,
                    format_valid=True,
                    actual_domain=planned.domain.value,
                    selected_tool=selected_tool,
                    tool_status=result.status,
                    assessment_status=assessment.get("status"),
                    unresolved_gaps=gaps,
                    evidence_ids=evidence_ids,
                    workflow_complete=workflow_complete,
                    validator_passed=bool(assessment.get("validator_passed")),
                    expected_outcome_matched=expected_outcome_matched,
                )
            )
        case_consistency.append(len(set(outcomes)) == 1)

    total = len(runs)
    return RatingCredibilityEvaluation(
        total_questions=total,
        format_success_rate=sum(item.format_valid for item in runs) / total,
        route_accuracy=sum(
            item.actual_domain
            == next(case.expected_domain for case in golden_set.cases if case.id == item.case_id)
            for item in runs
        )
        / total,
        tool_selection_accuracy=sum(
            item.selected_tool
            == next(case.expected_tool for case in golden_set.cases if case.id == item.case_id)
            for item in runs
        )
        / total,
        workflow_completion_rate=sum(item.workflow_complete for item in runs) / total,
        validator_pass_rate=sum(item.validator_passed for item in runs) / total,
        expected_outcome_accuracy=sum(item.expected_outcome_matched for item in runs) / total,
        citation_locator_rate=(located_citations / total_citations if total_citations else 1.0),
        explicit_gap_rate=(
            sum(explicit_gap_checks) / len(explicit_gap_checks) if explicit_gap_checks else 1.0
        ),
        paraphrase_consistency=sum(case_consistency) / len(case_consistency),
        runs=runs,
    )


def main() -> int:
    """Run the real offline fact store and persist machine-readable metrics."""
    root = Path(__file__).resolve().parents[2]
    golden = RatingCredibilityGoldenSet.load(Path(__file__).with_name("rating_credibility.v1.json"))
    evaluation = run_rating_credibility_evaluation(golden, root)
    serialized = json.dumps(evaluation.model_dump(mode="json"), ensure_ascii=False, indent=2)
    output_path = root / "logs" / "output" / "rating_credibility_evaluation.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(serialized, encoding="utf-8")
    print(serialized)
    print(f"[产物] {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
