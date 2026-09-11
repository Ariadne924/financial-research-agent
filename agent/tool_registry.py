"""Allowlisted, typed execution boundary for every agent tool call."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from agent.fact_ledger import FactRecord
from agent.schemas import Evidence, ToolCall, ToolResult
from financial_core.metric_ontology import MetricOntology, default_metric_ontology


class MetricResolutionError(ValueError):
    """A structured value cannot be assigned one accounting meaning safely."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel] | None = None
    risk_class: Literal["low", "medium", "high"] = "low"


ToolHandler = Callable[[dict[str, Any]], dict[str, Any]]


class ToolRegistry:
    """The only route from an agent plan to executable project code."""

    def __init__(self, *, metric_ontology: MetricOntology | None = None) -> None:
        self._tools: dict[str, tuple[ToolSpec, ToolHandler]] = {}
        self._metric_ontology = metric_ontology or default_metric_ontology()

    def _normalize_metric(self, item: dict[str, Any], *, value_field: str) -> dict[str, Any]:
        normalized = dict(item)
        raw_value = normalized.get(value_field)
        if value_field == "source_value" and raw_value is None:
            raw_value = normalized.get("value")
        if raw_value is None:
            return normalized
        original_label = str(normalized.get("original_label") or "").strip()
        if not original_label:
            return normalized
        resolution = self._metric_ontology.resolve(original_label)
        if resolution.status == "resolved":
            supplied_metric_id = normalized.get("metric_id")
            if supplied_metric_id and supplied_metric_id != resolution.metric_id:
                raise MetricResolutionError(
                    "指标编号与原始披露名称不一致："
                    f"{original_label!r} 应为 {resolution.metric_id}，"
                    f"收到 {supplied_metric_id}。"
                )
            normalized["metric_id"] = resolution.metric_id
            return normalized
        candidates = ", ".join(resolution.candidate_metric_ids) or "无受控候选"
        if resolution.status == "ambiguous":
            raise MetricResolutionError(
                f"指标口径有歧义：{original_label!r}；候选为 {candidates}。"
            )
        raise MetricResolutionError(
            f"指标未进入受控本体：{original_label!r}；请先登记稳定 metric_id。"
        )

    def register(self, spec: ToolSpec, handler: ToolHandler) -> None:
        if spec.name in self._tools:
            raise ValueError(f"工具已注册：{spec.name}")
        self._tools[spec.name] = (spec, handler)

    def descriptions(
        self,
        visible_names: list[str] | None = None,
    ) -> list[dict[str, str]]:
        allowed = None if visible_names is None else set(visible_names)
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "risk_class": spec.risk_class,
            }
            for spec, _handler in self._tools.values()
            if allowed is None or spec.name in allowed
        ]

    def execute(self, call: ToolCall, *, approved: bool = False) -> ToolResult:
        started = time.perf_counter()
        registered = self._tools.get(call.tool)
        if registered is None:
            return self._result(call, "rejected", started, error=f"工具未在允许列表：{call.tool}")
        spec, handler = registered
        if spec.risk_class == "high" and not approved:
            return self._result(
                call,
                "rejected",
                started,
                error=f"高风险工具需要人工批准：{call.tool}",
            )
        try:
            arguments = call.arguments
            if spec.input_model is not None:
                arguments = spec.input_model.model_validate(arguments).model_dump()
            raw = handler(arguments)
            evidence = [
                Evidence.model_validate(self._normalize_metric(item, value_field="source_value"))
                for item in raw.get("evidence", [])
            ]
            output = raw.get("output", {})
            facts = [
                FactRecord.model_validate(self._normalize_metric(item, value_field="value"))
                for item in raw.get("facts", [])
            ]
            if not facts and output.get("summary_kind") == "fact" and evidence:
                summary = str(output.get("summary") or "").strip()
                if summary:
                    evidence_ids = tuple(item.id for item in evidence)
                    digest_input = json.dumps(
                        {"text": summary, "evidence_ids": evidence_ids},
                        ensure_ascii=False,
                        sort_keys=True,
                    )
                    facts = [
                        FactRecord(
                            fact_id=(
                                "FACT-LEGACY-"
                                + hashlib.sha256(digest_input.encode("utf-8")).hexdigest()[:20]
                            ),
                            text=summary,
                            evidence_ids=evidence_ids,
                            evidence_label="unknown",
                            confidence="medium",
                        )
                    ]
            known_evidence_ids = {item.id for item in evidence}
            unknown_fact_evidence = sorted(
                {
                    evidence_id
                    for fact in facts
                    for evidence_id in fact.evidence_ids
                    if evidence_id not in known_evidence_ids
                }
            )
            if unknown_fact_evidence:
                return self._result(
                    call,
                    "rejected",
                    started,
                    error=(
                        "事实引用了本次工具结果中不存在的证据：" + ", ".join(unknown_fact_evidence)
                    ),
                )
            return self._result(
                call,
                "success",
                started,
                output=output,
                evidence=evidence,
                facts=facts,
            )
        except (ValidationError, MetricResolutionError) as exc:
            return self._result(call, "rejected", started, error=f"工具参数不符合契约：{exc}")
        except Exception as exc:  # tools fail as data; the graph decides whether to continue
            return self._result(call, "failed", started, error=f"{type(exc).__name__}: {exc}")

    @staticmethod
    def _result(call, status, started, output=None, evidence=None, facts=None, error=None):
        return ToolResult(
            step_id=call.step_id,
            tool=call.tool,
            status=status,
            output=output or {},
            evidence=evidence or [],
            facts=facts or [],
            error=error,
            duration_ms=round((time.perf_counter() - started) * 1000),
        )
