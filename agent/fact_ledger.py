"""Append-only, evidence-backed facts used by downstream reasoning.

The ledger is deliberately small at its interface: callers can append a
verified fact and read facts back.  Corrections are represented by a new fact
that points to the superseded fact; an existing record is never overwritten.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EvidenceLabel = Literal[
    "fact_source_reported",
    "fact_provider_standardized",
    "derived_calculation",
    "issuer_management_claim",
    "management_adjusted",
    "analyst_adjusted",
    "analyst_interpretation",
    "assumption_user_provided",
    "assumption_inferred",
    "estimate_consensus",
    "stale_source",
    "contradicted_source",
    "missing_required_source",
    "unknown",
]


class FactConflictError(ValueError):
    """Raised when a caller tries to rewrite an existing fact identifier."""


class FactLedgerCorruptionError(ValueError):
    """Raised when persisted records violate append-only ledger invariants."""


class FactRecord(BaseModel):
    """One immutable, atomic assertion with direct evidence provenance."""

    model_config = ConfigDict(frozen=True)

    schema_version: int = Field(default=1, ge=1)
    fact_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{2,127}$")
    text: str = Field(min_length=1)
    evidence_ids: tuple[str, ...] = Field(min_length=1)
    evidence_label: EvidenceLabel
    confidence: Literal["high", "medium", "low"] = "high"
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
    period_end: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    period_type: str | None = None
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
    value: str | None = None
    currency: str | None = None
    unit: str | None = None
    calculation_ids: tuple[str, ...] = ()
    disclosed_at: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    valid_from: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    valid_to: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    supersedes_fact_id: str | None = None
    revision_reason: str | None = None

    @field_validator("evidence_ids")
    @classmethod
    def evidence_ids_are_unique_and_nonempty(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        cleaned = tuple(item.strip() for item in value)
        if any(not item for item in cleaned):
            raise ValueError("evidence_ids cannot contain blank identifiers")
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("evidence_ids must be unique")
        return cleaned

    @model_validator(mode="after")
    def structured_financial_value_has_coordinates(self) -> FactRecord:
        if self.value is None:
            return self
        required = {
            "metric_id": self.metric_id,
            "original_label": self.original_label,
            "period_end": self.period_end,
            "period_type": self.period_type,
            "consolidation_scope": self.consolidation_scope,
            "unit": self.unit,
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            raise ValueError(
                "structured financial facts require coordinates: " + ", ".join(missing)
            )
        return self

    @model_validator(mode="after")
    def validity_interval_is_ordered(self) -> FactRecord:
        if self.valid_from and self.valid_to and self.valid_from > self.valid_to:
            raise ValueError("valid_from cannot be after valid_to")
        if self.supersedes_fact_id and not self.revision_reason:
            raise ValueError("a fact revision requires revision_reason")
        return self


class FactLedger:
    """File-backed append-only ledger with idempotent replay."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self._records: dict[str, FactRecord] = {}
        if path is not None and path.exists():
            self._load(path)

    def append(self, fact: FactRecord) -> FactRecord:
        existing = self._records.get(fact.fact_id)
        if existing is not None:
            if existing == fact:
                return existing
            raise FactConflictError(
                f"fact_id {fact.fact_id!r} already exists with different content; "
                "append a new fact_id and set supersedes_fact_id instead"
            )
        if fact.supersedes_fact_id and fact.supersedes_fact_id not in self._records:
            raise FactConflictError(
                f"supersedes_fact_id {fact.supersedes_fact_id!r} does not exist in the ledger"
            )
        if fact.supersedes_fact_id:
            previous = self._records[fact.supersedes_fact_id]
            coordinates = (
                "entity_id",
                "metric_id",
                "period_end",
                "period_type",
                "consolidation_scope",
            )
            changed = [
                field for field in coordinates if getattr(previous, field) != getattr(fact, field)
            ]
            if changed:
                raise FactConflictError(
                    "事实修订不能改变财务坐标；发生变化的字段：" + "、".join(changed)
                )
            if (
                previous.disclosed_at
                and fact.disclosed_at
                and fact.disclosed_at < previous.disclosed_at
            ):
                raise FactConflictError("事实修订的披露时间不能早于被修订事实")
        self._records[fact.fact_id] = fact
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(fact.model_dump(mode="json"), ensure_ascii=False))
                handle.write("\n")
        return fact

    def get(self, fact_id: str) -> FactRecord | None:
        return self._records.get(fact_id)

    def all(self) -> tuple[FactRecord, ...]:
        return tuple(self._records.values())

    def history(
        self,
        *,
        entity_id: str | None = None,
        metric_id: str | None = None,
        period_end: str | None = None,
        consolidation_scope: str | None = None,
    ) -> tuple[FactRecord, ...]:
        """Return every matching immutable version in append order."""

        filters = {
            "entity_id": entity_id,
            "metric_id": metric_id,
            "period_end": period_end,
            "consolidation_scope": consolidation_scope,
        }
        return tuple(
            record
            for record in self._records.values()
            if all(
                expected is None or getattr(record, field) == expected
                for field, expected in filters.items()
            )
        )

    def active_as_of(
        self,
        disclosed_as_of: str,
        *,
        entity_id: str | None = None,
        metric_id: str | None = None,
        period_end: str | None = None,
        consolidation_scope: str | None = None,
    ) -> tuple[FactRecord, ...]:
        """Resolve facts available at a disclosure date without deleting history.

        Independent, non-revision facts may remain active together.  This is
        intentional: recency alone is not sufficient to collapse conflicting
        sources into one allegedly authoritative value.
        """

        eligible = tuple(
            record
            for record in self.history(
                entity_id=entity_id,
                metric_id=metric_id,
                period_end=period_end,
                consolidation_scope=consolidation_scope,
            )
            if record.disclosed_at is not None and record.disclosed_at <= disclosed_as_of
        )
        superseded_ids = {
            record.supersedes_fact_id
            for record in eligible
            if record.supersedes_fact_id is not None
        }
        return tuple(record for record in eligible if record.fact_id not in superseded_ids)

    def _load(self, path: Path) -> None:
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    fact = FactRecord.model_validate_json(line)
                except Exception as exc:
                    raise FactLedgerCorruptionError(
                        f"invalid fact ledger record at line {line_number}: {exc}"
                    ) from exc
                existing = self._records.get(fact.fact_id)
                if existing is not None and existing != fact:
                    raise FactLedgerCorruptionError(
                        f"conflicting fact_id {fact.fact_id!r} at line {line_number}"
                    )
                self._records[fact.fact_id] = fact
