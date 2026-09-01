"""Typed contracts shared by planners, tools, verifiers, and the UI."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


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
    id: str
    source: str
    locator: str
    excerpt: str | None = None
    sha256: str | None = None


class ToolResult(BaseModel):
    step_id: str
    tool: str
    status: Literal["success", "failed", "rejected"]
    output: dict[str, Any] = Field(default_factory=dict)
    evidence: list[Evidence] = Field(default_factory=list)
    error: str | None = None
    duration_ms: int = 0


class Claim(BaseModel):
    id: str
    text: str
    kind: Literal["fact", "inference", "opinion"]
    evidence_ids: list[str] = Field(default_factory=list)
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
            "type": "kind",
            "evidence": "evidence_ids",
            "calculations": "calculation_ids",
        }
        for alias, canonical in alias_map.items():
            if canonical not in normalized and alias in normalized:
                normalized[canonical] = normalized[alias]
        for field in ("evidence_ids", "calculation_ids"):
            if isinstance(normalized.get(field), str):
                normalized[field] = [normalized[field]]
        return normalized


class AgentDecision(BaseModel):
    """One model-proposed next action; the harness remains authoritative."""

    kind: Literal["tool", "final"]
    purpose: str = Field(min_length=1)
    tool: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    claims: list[Claim] = Field(default_factory=list)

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


class VerificationReport(BaseModel):
    passed: bool
    issues: list[VerificationIssue] = Field(default_factory=list)
    checked_claims: int = 0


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
    verification: VerificationReport
    skills: list[SkillVersion] = Field(default_factory=list)
    model_calls: list[ModelCallRecord] = Field(default_factory=list)
    events: list[RunEvent] = Field(default_factory=list)
    stop_reason: str | None = None
    manifest_path: str | None = None
