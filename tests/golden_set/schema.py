"""Typed, reusable contract for source-grounded Golden Set cases."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

ResearchDomain = Literal[
    "财务分析",
    "估值建模",
    "股东分析",
    "产业链分析",
    "子公司分析",
    "新闻分析",
    "风险分析",
    "机构评级核验",
]
CaseCategory = Literal["financial_extraction", "dcf_sensitivity"]


class GoldenSource(BaseModel):
    """One public document location supporting a standard answer."""

    file: str = Field(min_length=1)
    page: int = Field(ge=1)
    fields: list[str] = Field(default_factory=list)


class GoldenExpected(BaseModel):
    """Known-good numeric answer and accepted absolute tolerance."""

    values: dict[str, float]
    matrix: list[list[float]] = Field(default_factory=list)
    unit: str = Field(min_length=1)
    tolerance: float = Field(gt=0)
    sources: list[GoldenSource] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_matrix(self):
        if self.matrix and (len(self.matrix) != 5 or any(len(row) != 5 for row in self.matrix)):
            raise ValueError("DCF sensitivity matrix must be exactly 5x5")
        return self


class GoldenCase(BaseModel):
    """One research intent with paraphrases and an auditable standard answer."""

    id: str = Field(min_length=1)
    issuer: str = Field(min_length=1)
    ticker: str = Field(pattern=r"^\d{6}(?:\.SZ)?$")
    category: CaseCategory
    intent: str = Field(min_length=1)
    question_variants: list[str] = Field(min_length=3)
    expected_domain: ResearchDomain
    expected_tools: list[str] = Field(min_length=1)
    required_evidence: list[str] = Field(min_length=1)
    expected: GoldenExpected

    @model_validator(mode="after")
    def reject_duplicate_variants(self):
        normalized = {item.strip() for item in self.question_variants}
        if len(normalized) != len(self.question_variants):
            raise ValueError("question variants must be unique")
        return self


class GoldenSet(BaseModel):
    """Versioned collection shared by routing and correction evaluations."""

    schema_version: Literal[1]
    dataset_id: str = Field(min_length=1)
    cases: list[GoldenCase] = Field(min_length=1)

    @classmethod
    def load(cls, path: Path) -> GoldenSet:
        """Load and validate a UTF-8 JSON Golden Set."""
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))

    def case(self, case_id: str) -> GoldenCase:
        """Return one case by stable id or raise a descriptive KeyError."""
        for item in self.cases:
            if item.id == case_id:
                return item
        raise KeyError(f"unknown Golden Set case: {case_id}")

    def to_json(self) -> str:
        """Serialize deterministically for manifests and replay logs."""
        return json.dumps(self.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)


class RelationshipGoldenCase(BaseModel):
    """One relationship intent with an evidence-backed expected subgraph."""

    id: str = Field(min_length=1)
    issuer: str = Field(min_length=1)
    ticker: str = Field(pattern=r"^\d{6}(?:\.SZ)?$")
    intent: str = Field(min_length=1)
    question_variants: list[str] = Field(min_length=3)
    expected_domain: ResearchDomain
    expected_tools: list[str] = Field(min_length=1)
    expected_edges: list[str] = Field(min_length=1)
    required_evidence_ids: list[str] = Field(min_length=1)
    expected_source_disclosure: bool = False
    sources: list[GoldenSource] = Field(min_length=1)

    @model_validator(mode="after")
    def reject_duplicate_relationship_variants(self):
        normalized = {item.strip() for item in self.question_variants}
        if len(normalized) != len(self.question_variants):
            raise ValueError("relationship question variants must be unique")
        return self


class RelationshipGoldenSet(BaseModel):
    """Versioned offline corpus for routing and evidence-lineage evaluation."""

    schema_version: Literal[1]
    dataset_id: str = Field(min_length=1)
    cases: list[RelationshipGoldenCase] = Field(min_length=1)

    @classmethod
    def load(cls, path: Path) -> RelationshipGoldenSet:
        """Load and validate a UTF-8 relationship Golden Set."""
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


class RagExpectedSource(BaseModel):
    """One independently verified document location expected in retrieval."""

    file: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)
    sheet: str | None = None
    cell_range: str | None = None
    modality: Literal["text", "table", "image"] | None = None


class RagGoldenCase(BaseModel):
    """One retrieval intent with paraphrases and an optional no-answer control."""

    id: str = Field(min_length=1)
    question_variants: list[str] = Field(min_length=3)
    expected_sources: list[RagExpectedSource] = Field(default_factory=list)
    expected_no_answer: bool = False
    require_all_sources: bool = False
    challenge_types: list[
        Literal[
            "direct",
            "paraphrase",
            "cross_page",
            "table",
            "image",
            "note",
            "period_conflict",
            "hard_negative",
        ]
    ] = Field(default_factory=lambda: ["direct"])

    @model_validator(mode="after")
    def validate_expected_sources(self):
        if self.expected_no_answer and self.expected_sources:
            raise ValueError("no-answer cases cannot declare expected sources")
        if not self.expected_no_answer and not self.expected_sources:
            raise ValueError("answerable RAG cases require expected sources")
        if len({item.strip() for item in self.question_variants}) != len(self.question_variants):
            raise ValueError("RAG question variants must be unique")
        return self


class RagGoldenSet(BaseModel):
    """Versioned retrieval dataset that is never part of the indexed corpus."""

    schema_version: Literal[1, 2]
    dataset_id: str = Field(min_length=1)
    cases: list[RagGoldenCase] = Field(min_length=1)

    @classmethod
    def load(cls, path: Path) -> RagGoldenSet:
        """Load and validate a UTF-8 RAG Golden Set."""
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


class RatingCredibilityExpected(BaseModel):
    """Expected bounded outcome for a rating-credibility question."""

    status: Literal["completed", "partial"]
    unresolved_gaps: list[str] = Field(default_factory=list)
    required_evidence_ids: list[str] = Field(default_factory=list)
    validator_passed: bool = True


class RatingCredibilityGoldenCase(BaseModel):
    """One rating-credibility intent and its natural-language paraphrases."""

    id: str = Field(min_length=1)
    question_variants: list[str] = Field(min_length=3)
    expected_domain: Literal["机构评级核验"]
    expected_tool: Literal["assess_rating_credibility"]
    expected: RatingCredibilityExpected

    @model_validator(mode="after")
    def reject_duplicate_rating_variants(self):
        normalized = {item.strip() for item in self.question_variants}
        if len(normalized) != len(self.question_variants):
            raise ValueError("rating-credibility question variants must be unique")
        return self


class RatingCredibilityGoldenSet(BaseModel):
    """Versioned offline evaluation cases for the fixed credibility workflow."""

    schema_version: Literal[1]
    dataset_id: str = Field(min_length=1)
    cases: list[RatingCredibilityGoldenCase] = Field(min_length=1)

    @classmethod
    def load(cls, path: Path) -> RatingCredibilityGoldenSet:
        """Load and validate a UTF-8 rating-credibility Golden Set."""
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


FundamentalTaskType = Literal[
    "fact_extraction",
    "enumeration",
    "comparative_calculation",
    "judgment_verification",
    "reasoning_analysis",
]
EvidenceModality = Literal["text", "table", "image"]
ExpectedBenchmarkStatus = Literal["satisfied", "concern", "unknown", "not_applicable"]


class FundamentalEvidenceGroup(BaseModel):
    """Interchangeable evidence that can satisfy one retrieval requirement."""

    id: str = Field(min_length=1)
    purpose: str = Field(min_length=4)
    acceptable_evidence_ids: list[str] = Field(default_factory=list)
    required: bool = True

    @model_validator(mode="after")
    def required_groups_need_candidates(self):
        if self.required and not self.acceptable_evidence_ids:
            raise ValueError("required evidence groups need at least one candidate")
        return self


class FundamentalDimensionExpectation(BaseModel):
    """Expected disposition of one mandatory benchmark direction."""

    dimension_id: str = Field(min_length=1)
    allowed_statuses: list[ExpectedBenchmarkStatus] = Field(min_length=1)
    required_metric_ids: list[str] = Field(default_factory=list)
    evidence_group_ids: list[str] = Field(default_factory=list)


class FundamentalGoldenCase(BaseModel):
    """CFQA-style intent plus MRMR-style evidence and hard-negative controls."""

    id: str = Field(min_length=1)
    issuer: str = Field(min_length=1)
    ticker: str = Field(pattern=r"^\d{6}(?:\.SZ)?$")
    intent: str = Field(min_length=1)
    question_variants: list[str] = Field(min_length=3)
    cfqa_task: FundamentalTaskType
    modalities: list[EvidenceModality] = Field(min_length=1)
    expected_domain: ResearchDomain
    expected_tools: list[str] = Field(min_length=1)
    evidence_groups: list[FundamentalEvidenceGroup] = Field(min_length=1)
    expected_dimensions: list[FundamentalDimensionExpectation] = Field(min_length=1)
    hard_negative_evidence_ids: list[str] = Field(default_factory=list)
    expected_no_answer: bool = False
    forbidden_claims: list[str] = Field(min_length=1)
    sources: list[GoldenSource] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_case_contract(self):
        variants = [item.strip() for item in self.question_variants]
        if len(set(variants)) != len(variants):
            raise ValueError("fundamental question variants must be unique")
        group_ids = [item.id for item in self.evidence_groups]
        if len(group_ids) != len(set(group_ids)):
            raise ValueError("fundamental evidence group ids must be unique")
        expected_ids = [item.dimension_id for item in self.expected_dimensions]
        if len(expected_ids) != len(set(expected_ids)):
            raise ValueError("fundamental dimension expectations must be unique")
        known_groups = set(group_ids)
        referenced_groups = {
            group_id for item in self.expected_dimensions for group_id in item.evidence_group_ids
        }
        if not referenced_groups.issubset(known_groups):
            raise ValueError("dimension expectation references an unknown evidence group")
        positive_ids = {
            evidence_id
            for group in self.evidence_groups
            for evidence_id in group.acceptable_evidence_ids
        }
        if positive_ids.intersection(self.hard_negative_evidence_ids):
            raise ValueError("hard negatives cannot also be acceptable evidence")
        if self.expected_no_answer and not any(
            "unknown" in item.allowed_statuses for item in self.expected_dimensions
        ):
            raise ValueError("no-answer cases must expect at least one unknown dimension")
        return self


class FundamentalGoldenSet(BaseModel):
    """Versioned benchmark for coverage, retrieval and bounded conclusions."""

    schema_version: Literal[1]
    dataset_id: str = Field(min_length=1)
    benchmark_id: str = Field(min_length=1)
    cases: list[FundamentalGoldenCase] = Field(min_length=1)

    @model_validator(mode="after")
    def reject_duplicate_case_ids(self):
        ids = [item.id for item in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("fundamental Golden Set case ids must be unique")
        return self

    @classmethod
    def load(cls, path: Path) -> FundamentalGoldenSet:
        """Load and validate a UTF-8 fundamental-analysis Golden Set."""
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))

    def covered_dimension_ids(self) -> set[str]:
        """Return all mandatory directions exercised by at least one case."""
        return {item.dimension_id for case in self.cases for item in case.expected_dimensions}
