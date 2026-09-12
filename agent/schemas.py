"""Typed contracts shared by planners, tools, verifiers, and the UI."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator

from agent.fact_ledger import EvidenceLabel, FactRecord
from agent.fundamental_benchmark import BenchmarkAssessment, BenchmarkDeclaration


class ResearchTask(BaseModel):
    question: str = Field(min_length=4, max_length=2000)
    input_files: list[str] = Field(default_factory=list)
    output_kind: Literal["investment_memo", "fact_check", "analysis"] = "analysis"
    constraints: list[str] = Field(default_factory=list)


class PlanStep(BaseModel):
    id: str
    tool: str
    purpose: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)

    @field_validator("id", mode="before")
    @classmethod
    def normalize_id(cls, value):
        return str(value)

    @field_validator("depends_on", mode="before")
    @classmethod
    def normalize_dependencies(cls, value):
        return [str(item) for item in (value or [])]


class TaskPlan(BaseModel):
    objective: str
    success_criteria: list[str]
    steps: list[PlanStep] = Field(default_factory=list, max_length=8)

    @field_validator("success_criteria", mode="before")
    @classmethod
    def normalize_success_criteria(cls, value):
        return [value] if isinstance(value, str) else value


class ToolCall(BaseModel):
    step_id: str
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class Evidence(BaseModel):
    """One immutable evidence record; ``id`` identifies the exact source span."""

    model_config = ConfigDict(frozen=True, populate_by_name=True)

    schema_version: int = Field(default=2, ge=1)
    id: str = Field(min_length=1)
    source_id: str | None = None
    source: str = Field(min_length=1)
    locator: str = Field(min_length=1)
    excerpt: str | None = None
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")
    content_sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")
    document_id: str | None = None
    element_id: str | None = None
    source_type: str | None = None
    publication_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    retrieved_at: str | None = None
    document_period: str | None = None
    entity_id: str | None = None
    metric_id: str | None = None
    original_label: str | None = None
    statement: (
        Literal[
            "income_statement",
            "balance_sheet",
            "cash_flow",
            "equity",
            "segment_kpi",
            "notes",
            "other",
        ]
        | None
    ) = None
    observation_period_end: str | None = Field(
        default=None,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
    )
    observation_period_type: str | None = None
    consolidation_scope: (
        Literal[
            "consolidated",
            "parent_company",
            "subsidiary",
            "segment",
            "not_applicable",
            "unknown",
        ]
        | None
    ) = None
    source_value: str | None = Field(
        default=None,
        validation_alias=AliasChoices("source_value", "value"),
    )
    currency: str | None = None
    unit: str | None = None
    evidence_label: EvidenceLabel = "unknown"
    confidence: Literal["high", "medium", "low"] = "high"

    @field_validator("id", "source", "locator", "source_id", mode="after")
    @classmethod
    def identity_fields_are_not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("evidence identity fields cannot be blank")
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def structured_financial_evidence_has_coordinates(self) -> Evidence:
        if self.source_value is None:
            return self
        required = {
            "source_id": self.source_id,
            "metric_id": self.metric_id,
            "original_label": self.original_label,
            "statement": self.statement,
            "observation_period_end": self.observation_period_end,
            "observation_period_type": self.observation_period_type,
            "consolidation_scope": self.consolidation_scope,
            "unit": self.unit,
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            raise ValueError(
                "structured financial evidence requires financial coordinates: "
                + ", ".join(missing)
            )
        return self


class RetrievalRoute(BaseModel):
    """One inspectable route used to collect candidate evidence."""

    model_config = ConfigDict(frozen=True)

    name: Literal[
        "original",
        "issuer_identity",
        "metric_ontology",
        "document_structure",
        "semantic_candidate",
    ]
    query: str = Field(min_length=2)
    retrieval_profile: str


class EvidenceQueryPlan(BaseModel):
    """Normalized research intent used by the evidence compiler."""

    model_config = ConfigDict(frozen=True)

    question: str
    entity_id: str | None = None
    issuer_name: str | None = None
    metric_status: Literal["resolved", "ambiguous", "unresolved"]
    metric_id: str | None = None
    candidate_metric_ids: tuple[str, ...] = ()
    period_year: int | None = Field(default=None, ge=2000, le=2100)
    period_type: str | None = None
    period_basis: Literal["reported_cumulative", "single_period", "point_in_time", "unknown"] = (
        "unknown"
    )
    consolidation_scope: Literal[
        "consolidated", "parent_company", "subsidiary", "segment", "unknown"
    ] = "unknown"
    routes: tuple[RetrievalRoute, ...] = Field(min_length=1)


class EvidenceBundleItem(BaseModel):
    """One source-preserving extract selected for the current question."""

    model_config = ConfigDict(frozen=True)

    evidence: Evidence
    source_content_sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    retrieval_routes: tuple[str, ...] = Field(min_length=1)
    rerank_score: float = Field(ge=0.0, le=1.0)
    rank: int = Field(ge=1)


class EvidenceBundle(BaseModel):
    """Question-specific, extractive evidence passed to downstream reasoning."""

    model_config = ConfigDict(frozen=True)

    schema_version: Literal[1] = 1
    bundle_id: str = Field(pattern=r"^EB-[0-9a-f]{20}$")
    question: str
    corpus_fingerprint: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    query_plan: EvidenceQueryPlan
    items: tuple[EvidenceBundleItem, ...] = ()
    omitted_evidence_ids: tuple[str, ...] = ()
    compression_method: Literal["extractive-window-v1"] = "extractive-window-v1"
    status: Literal["complete", "partial", "no_answer"]
    missing_source_types: tuple[str, ...] = ()
    gap_reason: str | None = None

    @model_validator(mode="after")
    def evidence_ids_are_unique(self) -> EvidenceBundle:
        identifiers = [item.evidence.id for item in self.items]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("an evidence bundle cannot contain duplicate evidence identifiers")
        return self


class ToolResult(BaseModel):
    step_id: str
    tool: str
    status: Literal["success", "failed", "rejected"]
    output: dict[str, Any] = Field(default_factory=dict)
    evidence: list[Evidence] = Field(default_factory=list)
    facts: list[FactRecord] = Field(default_factory=list)
    error: str | None = None
    duration_ms: int = 0


class Claim(BaseModel):
    id: str
    text: str
    kind: Literal["fact", "inference", "opinion"]
    evidence_ids: list[str] = Field(default_factory=list)
    fact_ids: list[str] = Field(default_factory=list)
    calculation_ids: list[str] = Field(default_factory=list)
    falsifier: str | None = None

    @model_validator(mode="before")
    @classmethod
    def normalize_common_model_aliases(cls, value):
        """Accept common LLM aliases while preserving one canonical contract."""
        if not isinstance(value, dict):
            return value
        normalized = dict(value)
        alias_map = {
            "statement": "text",
            "content": "text",
            "type": "kind",
            "evidence": "evidence_ids",
            "facts": "fact_ids",
            "calculations": "calculation_ids",
        }
        for alias, canonical in alias_map.items():
            if canonical not in normalized and alias in normalized:
                normalized[canonical] = normalized[alias]
        for field in ("evidence_ids", "fact_ids", "calculation_ids"):
            if isinstance(normalized.get(field), str):
                normalized[field] = [normalized[field]]
        kind_aliases = {"view": "opinion", "reasoning": "inference"}
        normalized["kind"] = kind_aliases.get(normalized.get("kind"), normalized.get("kind"))
        return normalized


class AgentDecision(BaseModel):
    """One model-proposed next action; the harness remains authoritative."""

    kind: Literal["tool", "final"]
    purpose: str = Field(min_length=1)
    tool: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    claims: list[Claim] = Field(default_factory=list)
    benchmark_declarations: list[BenchmarkDeclaration] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def unwrap_common_response_envelopes(cls, value):
        """Recover the decision when a provider wraps a repaired JSON object."""
        if not isinstance(value, dict) or "kind" in value:
            return value
        for key in ("decision", "result", "invalid_decision"):
            nested = value.get(key)
            if isinstance(nested, dict) and "kind" in nested:
                return nested
        return value

    @model_validator(mode="after")
    def validate_decision_shape(self):
        if self.kind == "tool" and not self.tool:
            raise ValueError("tool decision requires a tool name")
        if self.kind == "final" and self.tool is not None:
            raise ValueError("final decision cannot request a tool")
        return self


class VerificationIssue(BaseModel):
    code: str
    message: str
    claim_id: str | None = None


class EntailmentVerdict(BaseModel):
    """Independent check result for one candidate analytical claim."""

    claim_id: str
    status: Literal["entailed", "contradicted", "insufficient"]
    evidence_ids: list[str] = Field(default_factory=list)
    reason: str
    verifier: str
    prompt_version: str = "entailment-gate-v1"


class VerificationReport(BaseModel):
    passed: bool
    issues: list[VerificationIssue] = Field(default_factory=list)
    checked_claims: int = 0
    publishable_claim_ids: list[str] = Field(default_factory=list)
    entailment_verdicts: list[EntailmentVerdict] = Field(default_factory=list)


class SkillVersion(BaseModel):
    name: str
    sha256: str
    path: str


class ModelCallRecord(BaseModel):
    stage: str
    model: str
    prompt_sha256: str
    response_sha256: str | None = None
    duration_ms: int
    status: Literal["success", "failed"]
    error: str | None = None
    prompt_version: str = "legacy-v1"
    temperature: float = 0.0
    request_payload: str | None = None
    response_payload: str | None = None


class RunEvent(BaseModel):
    """One replayable event emitted by the agent harness."""

    kind: Literal[
        "run_started",
        "route",
        "plan",
        "tool_call",
        "tool_result",
        "verification",
        "benchmark",
        "error",
        "run_finished",
    ]
    stage: str
    status: Literal["started", "success", "failed", "rejected", "stopped"]
    detail: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=datetime.now)


class RunResult(BaseModel):
    schema_version: int = 1
    run_id: str
    status: Literal["completed", "degraded", "failed"]
    execution_mode: str
    task: ResearchTask
    plan: TaskPlan | None
    tool_results: list[ToolResult]
    claims: list[Claim]
    publishable_claims: list[Claim] = Field(default_factory=list)
    fact_ledger: list[FactRecord] = Field(default_factory=list)
    verification: VerificationReport
    benchmark: BenchmarkAssessment | None = None
    skills: list[SkillVersion] = Field(default_factory=list)
    model_calls: list[ModelCallRecord] = Field(default_factory=list)
    events: list[RunEvent] = Field(default_factory=list)
    stop_reason: str | None = None
    manifest_path: str | None = None
