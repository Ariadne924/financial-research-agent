"""Structured communication and calculation-provenance contracts for agents."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from enum import Enum
from numbers import Number
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from agent.calc_tools import discounted_cash_flow_present_value


class ReasoningScenario(str, Enum):
    """Four levels of financial-reasoning complexity."""

    DIRECT_LOOKUP = "A"
    COMPARATIVE = "B"
    BIVARIATE = "C"
    MULTIVARIATE = "D"


class EvidenceRef(BaseModel):
    """One auditable reference to a source location and optional raw value."""

    source_id: str
    document: str
    location: str
    value: str | None = None


class CalculationRef(BaseModel):
    """Proof that one numeric answer field came from an allowlisted function."""

    calculation_id: str
    function: str
    inputs: dict[str, Any]
    answer_path: str
    result: Any


class AgentTask(BaseModel):
    """Structured task sent from an orchestrator to a downstream agent."""

    task_id: str
    target_agent: str
    objective: str
    context_refs: list[EvidenceRef] = Field(default_factory=list)
    constraints: dict[str, Any] = Field(default_factory=dict)


class SelfVerificationItem(BaseModel):
    """One deterministic check of valuation logic reasonableness."""

    question: str = Field(min_length=1)
    passed: bool
    reasoning: str = Field(min_length=1)


class AgentResult(BaseModel):
    """Structured result returned to the orchestrator by every agent."""

    task_id: str
    agent_name: str
    status: Literal["success", "partial", "failed"] = "success"
    answer: dict[str, Any]
    reasoning_scenario: ReasoningScenario | None = None
    required_evidence: list[str] = Field(default_factory=list)
    evidence_used: list[EvidenceRef] = Field(default_factory=list)
    calculations: list[CalculationRef] = Field(default_factory=list)
    self_verification: list[SelfVerificationItem] = Field(default_factory=list)
    reconciliation_checks: list[SelfVerificationItem] = Field(default_factory=list)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    narrative: str = ""
    warnings: list[str] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=datetime.now)

    def compute_confidence(
        self,
        weights: dict[str, float] | None = None,
        threshold: float = 0.6,
    ) -> float:
        """Compute and persist confidence from applicable quality signals.

        The default weights are evidence 40%, reasoning complexity 20%,
        self-verification 30%, and reconciliation 10%. Signals with no data
        are excluded and the remaining weights are normalized.
        """
        if not 0 <= threshold <= 1:
            raise ValueError("threshold must be between 0 and 1")
        configured = {
            "evidence_coverage": 0.4,
            "reasoning_complexity": 0.2,
            "self_verification": 0.3,
            "reconciliation": 0.1,
        }
        if weights is not None:
            unknown = set(weights) - set(configured)
            if unknown:
                raise ValueError(f"unknown confidence weights: {sorted(unknown)}")
            configured.update(weights)
        if any(value < 0 for value in configured.values()):
            raise ValueError("confidence weights must be non-negative")

        used_locations = {item.location for item in self.evidence_used}
        evidence_score = (
            sum(item in used_locations for item in self.required_evidence)
            / len(self.required_evidence)
            if self.required_evidence
            else 1.0
        )
        complexity_scores = {
            ReasoningScenario.DIRECT_LOOKUP: 1.0,
            ReasoningScenario.COMPARATIVE: 0.9,
            ReasoningScenario.BIVARIATE: 0.75,
            ReasoningScenario.MULTIVARIATE: 0.6,
        }
        signals: dict[str, float] = {"evidence_coverage": evidence_score}
        if self.reasoning_scenario is not None:
            signals["reasoning_complexity"] = complexity_scores[
                self.reasoning_scenario
            ]
        if self.self_verification:
            signals["self_verification"] = sum(
                item.passed for item in self.self_verification
            ) / len(self.self_verification)
        if self.reconciliation_checks:
            signals["reconciliation"] = sum(
                item.passed for item in self.reconciliation_checks
            ) / len(self.reconciliation_checks)

        total_weight = sum(configured[name] for name in signals)
        if total_weight <= 0:
            raise ValueError("applicable confidence weights must sum above zero")
        score = sum(
            signals[name] * configured[name] for name in signals
        ) / total_weight
        self.confidence = round(score, 6)
        review_warning = "[置信度分级] 置信度低于阈值，建议人工复核。"
        if self.confidence < threshold and review_warning not in self.warnings:
            self.warnings.append(review_warning)
        return self.confidence


def _numeric_leaf_paths(value: Any, prefix: str = "") -> set[str]:
    if isinstance(value, bool):
        return set()
    if isinstance(value, Number):
        return {prefix}
    if isinstance(value, dict):
        paths: set[str] = set()
        for key, item in value.items():
            child = f"{prefix}.{key}" if prefix else str(key)
            paths.update(_numeric_leaf_paths(item, child))
        return paths
    if isinstance(value, (list, tuple)):
        paths = set()
        for index, item in enumerate(value):
            paths.update(_numeric_leaf_paths(item, f"{prefix}[{index}]"))
        return paths
    return set()


_PATH_TOKEN = re.compile(r"([^\.\[\]]+)|\[(\d+)\]")


def _resolve_answer_path(answer: dict[str, Any], path: str) -> Any:
    current: Any = answer
    tokens = list(_PATH_TOKEN.finditer(path))
    if not tokens or "".join(item.group(0) for item in tokens) != path:
        raise KeyError(path)
    for token in tokens:
        key, index = token.groups()
        current = current[int(index)] if index is not None else current[key]
    return current


class BaseAgent(ABC):
    """Common contract for data, valuation, risk, and report agents.

    Before writing any numeric field to :attr:`AgentResult.answer`, an
    implementation must call the corresponding pure function in
    :mod:`agent.calc_tools` and attach a :class:`CalculationRef`. Numeric text
    emitted by an LLM is untrusted narrative and must never be copied into
    ``answer``. ``run`` enforces this convention by degrading uncovered or
    mismatched numeric fields to ``partial``.

    ``run`` also checks evidence declared before execution against evidence
    locations actually used by the result.
    """

    name: str = "base_agent"
    confidence_weights: dict[str, float] | None = None
    confidence_threshold: float = 0.6

    @abstractmethod
    def declare_required_evidence(self, task: AgentTask) -> list[str]:
        """Declare source locations required before performing the task."""
        raise NotImplementedError

    @abstractmethod
    def execute(self, task: AgentTask) -> AgentResult:
        """Execute domain logic and return the structured result."""
        raise NotImplementedError

    def run(self, task: AgentTask) -> AgentResult:
        """Execute the agent, then enforce evidence and calculation gates."""
        required = self.declare_required_evidence(task)
        result = self.execute(task)
        result.agent_name = self.name
        result.required_evidence = required
        self._check_evidence(result, required)
        self._check_calculations(result)
        result.compute_confidence(
            weights=self.confidence_weights,
            threshold=self.confidence_threshold,
        )
        return result

    @staticmethod
    def _degrade(result: AgentResult) -> None:
        if result.status == "success":
            result.status = "partial"

    def _check_evidence(self, result: AgentResult, required: list[str]) -> None:
        used_locations = {item.location for item in result.evidence_used}
        missing = [item for item in required if item not in used_locations]
        if not missing:
            return
        result.warnings.append(
            f"[证据覆盖率核验] 声明需要但未在结果中引用的证据: {missing}"
        )
        if result.reasoning_scenario in (
            ReasoningScenario.BIVARIATE,
            ReasoningScenario.MULTIVARIATE,
        ):
            self._degrade(result)

    def _check_calculations(self, result: AgentResult) -> None:
        numeric_paths = _numeric_leaf_paths(result.answer)
        covered_paths: set[str] = set()
        for calculation in result.calculations:
            if not calculation.function.startswith("agent.calc_tools."):
                result.warnings.append(
                    "[数值计算证明] 非允许计算函数：" + calculation.function
                )
                continue
            try:
                answer_value = _resolve_answer_path(
                    result.answer, calculation.answer_path
                )
            except (KeyError, IndexError, TypeError):
                result.warnings.append(
                    "[数值计算证明] answer_path 不存在："
                    + calculation.answer_path
                )
                continue
            if answer_value != calculation.result:
                result.warnings.append(
                    "[数值计算证明] 计算结果与 answer 不一致："
                    + calculation.answer_path
                )
                continue
            prefix = calculation.answer_path
            covered_paths.update(
                path
                for path in numeric_paths
                if path == prefix
                or path.startswith(prefix + ".")
                or path.startswith(prefix + "[")
            )
        missing = sorted(numeric_paths - covered_paths)
        if missing:
            result.warnings.append(
                f"[数值计算证明] 未绑定确定性计算的 answer 数值字段: {missing}"
            )
            self._degrade(result)


class ExampleDCFAgent(BaseAgent):
    """Example DCF agent whose persisted numbers carry calculation proof."""

    name = "dcf_agent"

    def declare_required_evidence(self, task: AgentTask) -> list[str]:
        return ["现金流量表/预测自由现金流", "估值假设/WACC或折现率"]

    def execute(self, task: AgentTask) -> AgentResult:
        cash_flows = task.constraints.get("cash_flows")
        discount_rates = task.constraints.get("discount_rates")
        if not isinstance(cash_flows, (list, tuple)) or not cash_flows:
            raise ValueError("constraints.cash_flows must be a non-empty sequence")
        if not isinstance(discount_rates, (list, tuple)) or len(discount_rates) != 2:
            raise ValueError("constraints.discount_rates must contain exactly two rates")

        calculated = sorted(
            (
                discounted_cash_flow_present_value(cash_flows, float(rate)),
                float(rate),
            )
            for rate in discount_rates
        )
        valuation_range = [item[0] for item in calculated]
        calculations = [
            CalculationRef(
                calculation_id=f"dcf-pv-{index + 1}",
                function="agent.calc_tools.discounted_cash_flow_present_value",
                inputs={"cash_flows": list(cash_flows), "discount_rate": rate},
                answer_path=f"valuation_range[{index}]",
                result=value,
            )
            for index, (value, rate) in enumerate(calculated)
        ]
        return AgentResult(
            task_id=task.task_id,
            agent_name=self.name,
            answer={
                "valuation_range": valuation_range,
                "unit": str(task.constraints.get("unit", "元")),
            },
            reasoning_scenario=ReasoningScenario.MULTIVARIATE,
            evidence_used=list(task.context_refs),
            calculations=calculations,
            confidence=0.82,
            narrative="DCF现值由结构化现金流与折现率通过确定性工具生成。",
        )
