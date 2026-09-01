"""Deterministic numeric validator for structured multi-agent handoffs."""

from __future__ import annotations

from pydantic import BaseModel, Field

from agent.agent_protocol import (
    AgentResult,
    AgentTask,
    BaseAgent,
    ReasoningScenario,
    SelfVerificationItem,
)
from agent.numeric_match import match_numeric


class NumericComparison(BaseModel):
    """One actual/reference pair identified by its structured field name."""

    field: str = Field(min_length=1)
    actual: str = Field(min_length=1)
    reference: str = Field(min_length=1)


class ValidatorAgent(BaseAgent):
    """Validate numeric handoffs without asking an LLM to compare numbers."""

    name = "validator_agent"

    def declare_required_evidence(self, task: AgentTask) -> list[str]:
        return []

    def execute(self, task: AgentTask) -> AgentResult:
        raw_comparisons = task.constraints.get("comparisons")
        if not isinstance(raw_comparisons, list) or not raw_comparisons:
            raise ValueError("constraints.comparisons must be a non-empty list")
        comparisons = [
            NumericComparison.model_validate(item) for item in raw_comparisons
        ]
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
                    question=(
                        f"{check['field']} 是否在单位与披露精度容忍下勾稽？"
                    ),
                    passed=check["matched"],
                    reasoning=check["message"],
                )
                for check in checks
            ],
            narrative="数值由精度与单位感知的确定性匹配器核验。",
        )
