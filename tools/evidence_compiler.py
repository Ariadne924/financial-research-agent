"""Question-specific retrieval and source-preserving evidence compression.

``EvidenceCompiler.compile`` is the single public seam.  It hides query
normalization, multi-route retrieval, deduplication, coverage-aware selection,
and extractive compression while returning the project's immutable Evidence
Contract.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from agent.schemas import (
    Evidence,
    EvidenceBundle,
    EvidenceBundleItem,
    EvidenceQueryPlan,
    RetrievalRoute,
)
from financial_core.metric_ontology import MetricOntology, default_metric_ontology
from tools.corpus_registry import CorpusRegistry
from tools.corpus_retrieval import CorpusIndex, CorpusQuery, SearchHit


class EvidenceRequest(BaseModel):
    """Bounded request accepted by the evidence compilation seam."""

    model_config = ConfigDict(frozen=True)

    question: str = Field(min_length=2, max_length=1000)
    max_evidence: int = Field(default=6, ge=1, le=20)
    candidate_pool_size: int = Field(default=12, ge=2, le=20)
    issuer: str | None = None
    period_year: int | None = Field(default=None, ge=2000, le=2100)
    source_types: tuple[str, ...] = ()
    required_source_types: tuple[str, ...] = ()
    min_score: float = Field(default=0.12, ge=0.0, le=1.0)
    relative_score_floor: float = Field(default=0.45, ge=0.0, le=1.0)
    include_semantic_candidate: bool = False


class _Candidate(BaseModel):
    hit: SearchHit
    routes: tuple[str, ...]


_STRUCTURE_TERMS = {
    "income_statement": "合并利润表 主要会计数据 财务报表附注",
    "balance_sheet": "合并资产负债表 财务报表附注",
    "cash_flow": "合并现金流量表 现金流量表附注",
    "derived": "财务指标 计算口径",
}


class EvidenceCompiler:
    """Compile a small faithful evidence set from a versioned corpus index."""

    def __init__(
        self,
        index: CorpusIndex,
        *,
        metric_ontology: MetricOntology | None = None,
        issuer_registry: CorpusRegistry | None = None,
    ) -> None:
        self._index = index
        self._ontology = metric_ontology or default_metric_ontology()
        self._issuer_registry = issuer_registry or CorpusRegistry.load_optional(index.corpus_root)

    def compile(self, request: EvidenceRequest | str) -> EvidenceBundle:
        request = EvidenceRequest(question=request) if isinstance(request, str) else request
        plan = self._plan(
            request.question,
            request.include_semantic_candidate,
            explicit_issuer=request.issuer,
        )
        if request.period_year is not None:
            plan = plan.model_copy(update={"period_year": request.period_year})
        effective_issuer = plan.issuer_name
        merged: dict[str, SearchHit] = {}
        route_names: dict[str, set[str]] = defaultdict(set)
        for route in plan.routes:
            response = self._index.search(
                CorpusQuery(
                    query=route.query,
                    top_k=request.candidate_pool_size,
                    issuer=effective_issuer,
                    period_year=plan.period_year,
                    period_basis=plan.period_basis,
                    consolidation_scope=plan.consolidation_scope,
                    source_types=list(request.source_types),
                    min_score=request.min_score,
                    retrieval_profile=route.retrieval_profile,
                )
            )
            for hit in response.hits:
                route_names[hit.chunk_id].add(route.name)
                current = merged.get(hit.chunk_id)
                if current is None or hit.rerank_score > current.rerank_score:
                    merged[hit.chunk_id] = hit

        candidates = sorted(
            (
                _Candidate(hit=hit, routes=tuple(sorted(route_names[chunk_id])))
                for chunk_id, hit in merged.items()
            ),
            key=lambda item: (-item.hit.rerank_score, item.hit.chunk_id),
        )
        if candidates:
            score_floor = candidates[0].hit.rerank_score * request.relative_score_floor
            candidates = [item for item in candidates if item.hit.rerank_score >= score_floor]
        selected = self._coverage_aware_select(candidates, request)
        items = tuple(
            self._compile_item(candidate, rank, request.question, plan)
            for rank, candidate in enumerate(selected, start=1)
        )
        selected_ids = {item.hit.chunk_id for item in selected}
        omitted = tuple(
            f"rag-{item.hit.chunk_id}"
            for item in candidates
            if item.hit.chunk_id not in selected_ids
        )
        covered_types = {item.hit.source_type for item in selected}
        missing = tuple(
            source_type
            for source_type in dict.fromkeys(request.required_source_types)
            if source_type not in covered_types
        )
        status: Literal["complete", "partial", "no_answer"]
        if not items:
            status = "no_answer"
        elif missing:
            status = "partial"
        else:
            status = "complete"
        gap_reason = None
        if status == "no_answer":
            gap_reason = "多路检索均未找到达到相关性和定位要求的证据片段。"
        elif missing:
            gap_reason = "缺少必需来源类型：" + "、".join(missing)
        digest = hashlib.sha256(
            (
                request.question
                + "|"
                + self._index.corpus_fingerprint
                + "|"
                + "|".join(item.evidence.id for item in items)
            ).encode("utf-8")
        ).hexdigest()[:20]
        return EvidenceBundle(
            bundle_id=f"EB-{digest}",
            question=request.question,
            corpus_fingerprint=self._index.corpus_fingerprint,
            query_plan=plan,
            items=items,
            omitted_evidence_ids=omitted,
            status=status,
            missing_source_types=missing,
            gap_reason=gap_reason,
        )

    def _plan(
        self,
        question: str,
        include_semantic: bool,
        *,
        explicit_issuer: str | None = None,
    ) -> EvidenceQueryPlan:
        resolution = self._ontology.resolve(question)
        period_year, period_type, period_basis = self._reporting_period(question)
        consolidation_scope = self._consolidation_scope(question)
        issuer_name, entity_id = self._issuer(question, explicit_issuer)
        routes = [RetrievalRoute(name="original", query=question, retrieval_profile="baseline")]
        if issuer_name and issuer_name not in question:
            routes.append(
                RetrievalRoute(
                    name="issuer_identity",
                    query=f"{question} {issuer_name}",
                    retrieval_profile="baseline",
                )
            )
        if resolution.status == "resolved" and resolution.metric_id:
            definition = self._ontology.definition(resolution.metric_id)
            if definition is not None:
                aliases = [
                    alias.text for alias in definition.aliases if alias.relation == "equivalent"
                ]
                expanded = " ".join(dict.fromkeys([question, definition.canonical_name, *aliases]))
                routes.append(
                    RetrievalRoute(
                        name="metric_ontology",
                        query=expanded,
                        retrieval_profile="baseline",
                    )
                )
                structure_terms = _STRUCTURE_TERMS.get(definition.statement)
                if structure_terms:
                    routes.append(
                        RetrievalRoute(
                            name="document_structure",
                            query=f"{question} {structure_terms}",
                            retrieval_profile="baseline",
                        )
                    )
        if include_semantic:
            routes.append(
                RetrievalRoute(
                    name="semantic_candidate",
                    query=question,
                    retrieval_profile="local_semantic_candidate",
                )
            )
        return EvidenceQueryPlan(
            question=question,
            entity_id=entity_id,
            issuer_name=issuer_name,
            metric_status=resolution.status,
            metric_id=resolution.metric_id,
            candidate_metric_ids=resolution.candidate_metric_ids,
            period_year=period_year,
            period_type=period_type,
            period_basis=period_basis,
            consolidation_scope=consolidation_scope,
            routes=tuple(routes),
        )

    def _issuer(
        self,
        question: str,
        explicit_issuer: str | None,
    ) -> tuple[str | None, str | None]:
        if explicit_issuer:
            issuer = self._issuer_registry.resolve(explicit_issuer)
            if issuer is not None:
                return issuer.name, issuer.entity_id
            return explicit_issuer, None
        named_issuers = sorted(
            {
                document.issuer
                for document in self._index.documents
                if document.issuer and document.issuer in question
            },
            key=len,
            reverse=True,
        )
        if len(named_issuers) == 1:
            issuer = named_issuers[0]
            profile = self._issuer_registry.resolve(issuer)
            return issuer, profile.entity_id if profile is not None else None
        if len(named_issuers) > 1:
            return None, None
        issuers = self._issuer_registry.match_all(question)
        if len(issuers) == 1:
            return issuers[0].name, issuers[0].entity_id
        return None, None

    @staticmethod
    def _reporting_period(question: str) -> tuple[int | None, str | None, str]:
        year_match = re.search(r"20\d{2}", question)
        year = int(year_match.group()) if year_match else None
        if any(term in question for term in ("下半年", "H2", "h2")):
            return year, "H2", "single_period"
        if any(term in question for term in ("半年度", "上半年", "H1", "h1")):
            return year, "H1", "reported_cumulative"
        if any(term in question for term in ("全年", "年度", "年报", "FY", "fy")):
            return year, "FY", "reported_cumulative"
        quarter_terms = {
            "Q1": ("第一季度", "一季度", "Q1", "q1"),
            "Q2": ("第二季度", "二季度", "Q2", "q2"),
            "Q3": ("第三季度", "三季度", "Q3", "q3"),
            "Q4": ("第四季度", "四季度", "Q4", "q4"),
        }
        for period_type, terms in quarter_terms.items():
            if any(term in question for term in terms):
                asks_reported_value = any(
                    term in question for term in ("实际", "披露", "报告", "季报", "累计")
                )
                basis = (
                    "reported_cumulative"
                    if period_type == "Q1" or asks_reported_value
                    else "single_period"
                )
                return year, period_type, basis
        return year, None, "unknown"

    @staticmethod
    def _consolidation_scope(question: str) -> str:
        if "母公司" in question:
            return "parent_company"
        if "子公司" in question:
            return "subsidiary"
        if any(term in question for term in ("分部", "业务板块", "产品线")):
            return "segment"
        if any(term in question for term in ("合并口径", "合并报表", "合并财务报表")):
            return "consolidated"
        return "unknown"

    @staticmethod
    def _coverage_aware_select(
        candidates: list[_Candidate], request: EvidenceRequest
    ) -> list[_Candidate]:
        selected: list[_Candidate] = []
        selected_ids: set[str] = set()
        for source_type in dict.fromkeys(request.required_source_types):
            match = next(
                (item for item in candidates if item.hit.source_type == source_type),
                None,
            )
            if match is not None and match.hit.chunk_id not in selected_ids:
                selected.append(match)
                selected_ids.add(match.hit.chunk_id)
        for item in candidates:
            if len(selected) >= request.max_evidence:
                break
            if item.hit.chunk_id not in selected_ids:
                selected.append(item)
                selected_ids.add(item.hit.chunk_id)
        return selected[: request.max_evidence]

    def _compile_item(
        self,
        candidate: _Candidate,
        rank: int,
        question: str,
        plan: EvidenceQueryPlan,
    ) -> EvidenceBundleItem:
        hit = candidate.hit
        source_text = self._index.fetch(hit.chunk_id).text
        excerpt = self._extractive_window(source_text, question, modality=hit.modality)
        excerpt_hash = hashlib.sha256(excerpt.encode("utf-8")).hexdigest()
        evidence = Evidence(
            id=f"rag-{hit.chunk_id}",
            source_id=hit.document_id,
            source=hit.source_path,
            locator=hit.locator,
            excerpt=excerpt,
            sha256=hit.document_sha256,
            content_sha256=excerpt_hash,
            document_id=hit.document_id,
            element_id=hit.element_id,
            source_type=hit.source_type,
            document_period=(str(hit.period_year) if hit.period_year else None),
            entity_id=(
                plan.entity_id
                or (
                    profile.entity_id
                    if (profile := self._issuer_registry.resolve(hit.issuer)) is not None
                    else hit.issuer
                )
            ),
            metric_id=plan.metric_id,
            consolidation_scope=(
                plan.consolidation_scope if plan.consolidation_scope != "unknown" else "unknown"
            ),
            evidence_label="fact_source_reported",
            confidence="high" if hit.source_classification != "third_party_research" else "medium",
        )
        return EvidenceBundleItem(
            evidence=evidence,
            source_content_sha256=hit.content_sha256,
            retrieval_routes=candidate.routes,
            rerank_score=hit.rerank_score,
            rank=rank,
        )

    @staticmethod
    def _extractive_window(
        text: str,
        question: str,
        *,
        modality: str,
        max_chars: int = 420,
    ) -> str:
        """Select a contiguous source substring; never paraphrase or recalculate."""

        if len(text) <= max_chars or modality == "table":
            return text
        spans = [
            (match.start(), match.end(), match.group())
            for match in re.finditer(r"[^。！？!?；;\n]+[。！？!?；;]?", text)
            if match.group().strip()
        ]
        query_terms = set(re.findall(r"[A-Za-z]+|\d+(?:\.\d+)?", question.lower()))
        for block in re.findall(r"[\u4e00-\u9fff]+", question):
            query_terms.update(block[index : index + 2] for index in range(max(0, len(block) - 1)))
            if len(block) <= 8:
                query_terms.add(block)
        if not spans:
            return text[:max_chars]
        best_index = max(
            range(len(spans)),
            key=lambda index: sum(term in spans[index][2].lower() for term in query_terms),
        )
        start = spans[max(0, best_index - 1)][0]
        end = spans[min(len(spans) - 1, best_index + 1)][1]
        if end - start > max_chars:
            start = spans[best_index][0]
            end = min(spans[best_index][1], start + max_chars)
        return text[start:end]


__all__ = ["EvidenceCompiler", "EvidenceRequest"]
