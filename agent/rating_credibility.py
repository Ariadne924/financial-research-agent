"""Domain contracts for evidence-backed institution-rating credibility checks."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from agent.agent_protocol import EvidenceRef


class EvidenceStatus(StrEnum):
    """Three-state finding that never equates missing data with absence."""

    PRESENT = "present"
    CONFIRMED_ABSENT = "confirmed_absent"
    UNKNOWN = "unknown"


class EntityRelationKind(StrEnum):
    """Legal or operational relationship to a queried institution."""

    SELF = "self"
    ALIAS = "alias"
    PARENT = "parent"
    SUBSIDIARY = "subsidiary"
    ASSET_MANAGER = "asset_manager"
    PRODUCT = "product"
    NOMINEE = "nominee"
    UNCERTAIN = "uncertain"


class BusinessInvolvementKind(StrEnum):
    """Closed vocabulary for institution/company business relationships."""

    UNDERWRITING = "underwriting"
    SPONSORSHIP = "sponsorship"
    PRIVATE_PLACEMENT = "private_placement"
    MARGIN_FINANCING = "margin_financing"
    MARKET_MAKING = "market_making"
    OTHER = "other"


class AssumptionSourceKind(StrEnum):
    """Origin of an analyst's disclosed valuation or operating assumption."""

    COMPANY_GUIDANCE = "company_guidance"
    INSTITUTION_MODEL = "institution_model"
    INSTITUTION_INDEPENDENT = "institution_independent"
    INDUSTRY_CONSENSUS = "industry_consensus"
    UNCLEAR = "unclear"


class CoverageDimension(StrEnum):
    """Mandatory dimension in the rating-credibility workflow."""

    RATING = "rating"
    HOLDING = "holding"
    BUSINESS_INVOLVEMENT = "business_involvement"
    RATING_HISTORY = "rating_history"
    FORECAST_ACCURACY = "forecast_accuracy"
    ASSUMPTION_SOURCE = "assumption_source"


class InstitutionEntity(BaseModel):
    """One legal institution kept distinct from its aliases and affiliates."""

    entity_id: str = Field(min_length=1)
    canonical_name: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list)
    parent_entity_id: str | None = None
    relation_to_parent: EntityRelationKind | None = None


class HoldingRecord(BaseModel):
    """One dated holding finding for an institution or related legal entity."""

    holder_entity_id: str = Field(min_length=1)
    ticker: str = Field(min_length=1)
    status: EvidenceStatus
    holding_ratio: Decimal | None = Field(default=None, ge=0, le=1)
    as_of_date: date
    evidence: EvidenceRef


class RatingRecord(BaseModel):
    """One dated rating or target-price statement."""

    institution_id: str = Field(min_length=1)
    ticker: str = Field(min_length=1)
    report_date: date
    rating: str = Field(min_length=1)
    target_price: Decimal | None = Field(default=None, ge=0)
    analyst_name: str | None = None
    peer_median_target_price: Decimal | None = Field(default=None, ge=0)
    evidence: EvidenceRef


class BusinessInvolvementRecord(BaseModel):
    """One evidenced business relationship between an institution and issuer."""

    institution_entity_id: str = Field(min_length=1)
    ticker: str = Field(min_length=1)
    involvement_type: BusinessInvolvementKind
    project_date: date | None = None
    evidence: EvidenceRef


class ForecastRecord(BaseModel):
    """A historical institution forecast paired with the reported actual value."""

    institution_id: str = Field(min_length=1)
    ticker: str = Field(min_length=1)
    fiscal_period: str = Field(min_length=1)
    forecast_value: Decimal
    actual_value: Decimal
    evidence: EvidenceRef


class AssumptionSourceRecord(BaseModel):
    """Evidence-backed classification of one disclosed forecast assumption."""

    institution_id: str = Field(min_length=1)
    ticker: str = Field(min_length=1)
    assumption_name: str = Field(min_length=1)
    source_kind: AssumptionSourceKind
    evidence: EvidenceRef


class CoverageRecord(BaseModel):
    """Evidence that a dimension was checked even when no positive fact exists."""

    institution_id: str = Field(min_length=1)
    ticker: str = Field(min_length=1)
    dimension: CoverageDimension
    status: EvidenceStatus
    scope: str = Field(min_length=1)
    evidence: EvidenceRef

    @model_validator(mode="after")
    def reject_positive_coverage(self):
        if self.status == EvidenceStatus.PRESENT:
            raise ValueError("positive facts belong in their typed record table")
        return self


class RatingFactDataset(BaseModel):
    """Versioned, classified facts accepted by the rating fact store."""

    schema_version: int = Field(default=1, ge=1)
    entities: list[InstitutionEntity] = Field(default_factory=list)
    ratings: list[RatingRecord] = Field(default_factory=list)
    holdings: list[HoldingRecord] = Field(default_factory=list)
    business_involvements: list[BusinessInvolvementRecord] = Field(default_factory=list)
    forecasts: list[ForecastRecord] = Field(default_factory=list)
    assumptions: list[AssumptionSourceRecord] = Field(default_factory=list)
    coverage: list[CoverageRecord] = Field(default_factory=list)


class RatingCredibilityQuery(BaseModel):
    """Minimal query identifying the rating institution and listed security."""

    institution_name: str = Field(min_length=1)
    ticker: str = Field(min_length=1)
    as_of_date: date | None = None


class RatingEvidenceBundle(BaseModel):
    """All classified facts loaded for one credibility workflow run."""

    institution: InstitutionEntity
    entity_resolution_status: EvidenceStatus = EvidenceStatus.PRESENT
    related_entity_ids: list[str]
    ratings: list[RatingRecord] = Field(default_factory=list)
    holdings: list[HoldingRecord] = Field(default_factory=list)
    business_involvements: list[BusinessInvolvementRecord] = Field(default_factory=list)
    forecasts: list[ForecastRecord] = Field(default_factory=list)
    assumptions: list[AssumptionSourceRecord] = Field(default_factory=list)
    coverage: list[CoverageRecord] = Field(default_factory=list)


class DimensionFinding(BaseModel):
    """One mandatory workflow dimension and its three-state evidence result."""

    dimension: CoverageDimension
    status: EvidenceStatus
    reason: str = Field(min_length=1)
    record_count: int = Field(default=0, ge=0)
    evidence: list[EvidenceRef] = Field(default_factory=list)


class ForecastAccuracySummary(BaseModel):
    """Deterministically calculated historical forecast-error evidence."""

    status: EvidenceStatus
    observations: int = Field(ge=0)
    mean_signed_error: Decimal | None = None
    mean_absolute_error: Decimal | None = None
    evidence: list[EvidenceRef] = Field(default_factory=list)


class AssessmentSignal(BaseModel):
    """Association or distortion evidence kept as an independent signal."""

    status: EvidenceStatus
    reasons: list[str] = Field(default_factory=list)
    evidence: list[EvidenceRef] = Field(default_factory=list)


class WorkflowStepRecord(BaseModel):
    """One completed mandatory workflow node and its observable outcome."""

    stage: str = Field(min_length=1)
    status: str = Field(min_length=1)
    detail: str = Field(min_length=1)


class RatingCredibilityAssessment(BaseModel):
    """Auditable output of the fixed rating-credibility workflow."""

    query: RatingCredibilityQuery
    institution: InstitutionEntity
    status: str
    rating: DimensionFinding
    holding: DimensionFinding
    business_involvement: DimensionFinding
    rating_history: DimensionFinding
    forecast_accuracy: ForecastAccuracySummary
    assumption_source: DimensionFinding
    association_evidence: AssessmentSignal
    distortion_evidence: AssessmentSignal
    evidence_completeness: Decimal = Field(ge=0, le=1)
    unresolved_gaps: list[str] = Field(default_factory=list)
    workflow_trace: list[WorkflowStepRecord] = Field(default_factory=list)
    validator_passed: bool = False
    validation_issues: list[str] = Field(default_factory=list)
    requires_human_review: bool = False
    conclusion: str = Field(min_length=1)


__all__ = [
    "AssessmentSignal",
    "AssumptionSourceKind",
    "AssumptionSourceRecord",
    "BusinessInvolvementKind",
    "BusinessInvolvementRecord",
    "CoverageDimension",
    "CoverageRecord",
    "DimensionFinding",
    "EntityRelationKind",
    "EvidenceStatus",
    "ForecastAccuracySummary",
    "ForecastRecord",
    "HoldingRecord",
    "InstitutionEntity",
    "RatingCredibilityAssessment",
    "RatingCredibilityQuery",
    "RatingEvidenceBundle",
    "RatingFactDataset",
    "RatingRecord",
    "WorkflowStepRecord",
]
