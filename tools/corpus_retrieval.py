"""Versioned, source-located retrieval over the controlled research corpus.

The public seam is intentionally small: build/load one :class:`CorpusIndex`,
then call ``search`` or ``fetch``.  The first adapter is fully offline and uses
BM25 plus a deterministic character n-gram vector.  It is a reproducible lexical
vector baseline, not a claim of semantic embedding quality.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from tools.document_package import (
    DEFAULT_SOURCE_DIRECTORIES,
    DocumentElement,
    DocumentPackage,
    SourceDocument,
)

INDEX_SCHEMA_VERSION = 2


class CorpusChunk(BaseModel):
    """One immutable retrieval unit with enough metadata to verify its source."""

    chunk_id: str
    element_id: str | None = None
    document_id: str | None = None
    modality: Literal["text", "table", "image"] = "text"
    source_path: str
    source_type: str
    source_classification: str
    issuer: str | None = None
    period_year: int | None = None
    page: int | None = Field(default=None, ge=1)
    heading: str | None = None
    sheet: str | None = None
    table_id: str | None = None
    cell_range: str | None = None
    locator: str
    text: str = Field(min_length=1)
    document_sha256: str = Field(min_length=64, max_length=64)
    content_sha256: str = Field(min_length=64, max_length=64)
    parser: str


class SkippedDocument(BaseModel):
    """A source that could not produce searchable text without fabrication."""

    source_path: str
    reason: str


class CorpusBuildReport(BaseModel):
    """Deterministic build result returned without requiring callers to read files."""

    schema_version: Literal[2] = INDEX_SCHEMA_VERSION
    corpus_fingerprint: str
    document_count: int
    indexed_document_count: int
    needs_ocr_document_count: int
    text_element_count: int
    table_element_count: int
    image_element_count: int
    chunk_count: int
    skipped_documents: list[SkippedDocument] = Field(default_factory=list)
    index_path: str


class CorpusQuery(BaseModel):
    """Search request with optional metadata filters and an explicit result budget."""

    query: str = Field(min_length=2, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)
    issuer: str | None = None
    period_year: int | None = Field(default=None, ge=2000, le=2100)
    period_basis: Literal["reported_cumulative", "single_period", "point_in_time", "unknown"] = (
        "unknown"
    )
    consolidation_scope: Literal[
        "consolidated", "parent_company", "subsidiary", "segment", "unknown"
    ] = "unknown"
    source_types: list[str] = Field(default_factory=list)
    required_source_types: list[str] = Field(default_factory=list)
    min_score: float = Field(default=0.12, ge=0.0, le=1.0)
    retrieval_profile: Literal["baseline", "local_semantic_candidate"] = "baseline"


class SearchHit(BaseModel):
    """Ranked evidence candidate; score fields expose retrieval diagnostics."""

    chunk_id: str
    element_id: str | None = None
    document_id: str | None = None
    modality: Literal["text", "table", "image"] = "text"
    source_path: str
    source_type: str
    source_classification: str
    issuer: str | None = None
    period_year: int | None = None
    page: int | None = None
    sheet: str | None = None
    table_id: str | None = None
    cell_range: str | None = None
    locator: str
    excerpt: str
    document_sha256: str
    content_sha256: str
    bm25_score: float
    vector_score: float
    semantic_score: float = 0.0
    hybrid_score: float
    rerank_score: float
    rerank_signals: list[str] = Field(default_factory=list)


class SearchResponse(BaseModel):
    """Retrieval output that distinguishes evidence hits from an explicit gap."""

    query: str
    corpus_fingerprint: str
    retrieval_method: str = "bm25+hashed-character-ngram+metadata-rerank-v1"
    hits: list[SearchHit] = Field(default_factory=list)
    status: Literal["complete", "partial", "no_answer"] = "complete"
    missing_source_types: list[str] = Field(default_factory=list)
    no_answer: bool
    gap_reason: str | None = None


def _sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\u3000", " ")).strip()


def _tokens(text: str) -> list[str]:
    normalized = text.lower()
    tokens = re.findall(r"[a-z]+(?:\d+)?|\d+(?:\.\d+)?", normalized)
    for block in re.findall(r"[\u4e00-\u9fff]+", normalized):
        if len(block) == 1:
            tokens.append(block)
            continue
        tokens.extend(block[index : index + 2] for index in range(len(block) - 1))
        if len(block) <= 8:
            tokens.append(block)
    return tokens


def _ngrams(text: str) -> Counter[str]:
    compact = re.sub(r"\s+", "", text.lower())
    grams: Counter[str] = Counter()
    for size in (2, 3, 4):
        grams.update(compact[index : index + size] for index in range(len(compact) - size + 1))
    return grams


def _cosine(left: Counter[str], right: Counter[str]) -> float:
    if not left or not right:
        return 0.0
    dot = sum(value * right.get(key, 0) for key, value in left.items())
    left_norm = math.sqrt(sum(value * value for value in left.values()))
    right_norm = math.sqrt(sum(value * value for value in right.values()))
    return dot / (left_norm * right_norm) if left_norm and right_norm else 0.0


_DOMAIN_CONCEPTS = {
    "revenue": ("营业收入", "营收", "销售收入", "sales", "revenue"),
    "profit": ("归母净利润", "净利润", "盈利", "利润", "赚的钱", "profit", "earnings"),
    "cash_flow": ("经营现金流", "经营活动现金流", "现金流量", "cfo", "cash flow"),
    "capex": ("资本开支", "资本支出", "购建固定资产", "capex"),
    "debt": ("有息债务", "净债务", "借款", "偿债", "debt"),
    "pledge": ("股权质押", "股份质押", "质押", "pledge"),
    "export_control": ("出口许可", "出口管制", "许可证", "两用物项", "export license"),
    "contract": ("重大合同", "合同金额", "履行期限", "订单", "contract"),
    "price": ("锗价", "铟价", "产品价格", "price"),
    "production": ("产量", "产能", "production", "capacity"),
    "inventory": ("存货", "库存", "inventory"),
    "customer": ("客户", "下游", "应用领域", "customer", "end market"),
    "semiconductor": ("半导体", "磷化铟", "inp", "光通信", "红外"),
    "shareholder": ("股东", "持股", "股权结构", "shareholder", "ownership"),
}


def _semantic_features(text: str) -> Counter[str]:
    normalized = text.lower()
    features: Counter[str] = Counter()
    for concept, aliases in _DOMAIN_CONCEPTS.items():
        features[concept] = sum(normalized.count(alias.lower()) for alias in aliases)
        if not features[concept]:
            del features[concept]
    return features


def _retrieval_method(profile: str) -> str:
    if profile == "local_semantic_candidate":
        return "bm25+character-ngram+local-domain-semantic+metadata-rerank-candidate-v1"
    return "bm25+hashed-character-ngram+metadata-rerank-v1"


def _text_windows(text: str, *, max_chars: int, overlap: int) -> Iterable[str]:
    text = _normalize_text(text)
    if not text:
        return
    start = 0
    while start < len(text):
        end = min(len(text), start + max_chars)
        if end < len(text):
            split = max(text.rfind("。", start, end), text.rfind("；", start, end))
            if split > start + max_chars // 2:
                end = split + 1
        yield text[start:end]
        if end >= len(text):
            break
        start = max(start + 1, end - overlap)


def _rerank_bonus(query: str, chunk: CorpusChunk) -> tuple[float, list[str]]:
    """Return small, inspectable domain signals without altering recall scores."""

    upper = query.upper()
    signals = []
    bonus = 0.0
    if chunk.issuer and (
        chunk.issuer in query or (chunk.issuer == "云南锗业" and "002428" in query)
    ):
        bonus += 0.12
        signals.append("issuer_match")
    asks_for_annual = any(term in query for term in ("年报", "年度报告")) or (
        chunk.issuer and chunk.issuer in query and "USGS" not in upper
    )
    if (
        chunk.source_type == "annual_report"
        and asks_for_annual
        and re.search(r"20\d{2}", query)
        and not any(term in upper for term in ("Q1", "Q2", "Q3", "Q4", "季度", "半年度", "半年"))
    ):
        bonus += 0.16
        signals.append("annual_period_match")
    if "USGS" in upper and "USGS" in chunk.source_path.upper():
        bonus += 0.25
        signals.append("source_name_match")
    if any(term in query for term in ("营业收入", "营收", "归母", "净利润", "现金流", "同比")) and (
        "主要会计数据和财务指标" in chunk.text
    ):
        bonus += 0.28
        signals.append("financial_summary_page")
    if any(
        term in upper
        for term in ("CFO", "经营现金流", "经营活动现金流", "现金等价物", "资本开支", "现金流量表")
    ) and any(
        term in chunk.text
        for term in ("合并现金流量表", "经营活动产生的现金流量净额", "期末现金及现金等价物余额")
    ):
        bonus += 0.28
        signals.append("cash_flow_statement")
    if any(term in query for term in ("各产品", "分产品", "营业收入构成", "卖了多少钱")) and any(
        term in chunk.text for term in ("分产品", "营业收入构成")
    ):
        bonus += 0.24
        signals.append("segment_table")
    if (
        "存货" in query
        and "存货" in chunk.text
        and any(term in chunk.text for term in ("期末余额", "资产负债表", "账面价值"))
    ):
        bonus += 0.16
        signals.append("inventory_statement")
    if "质押" in query and "质押" in chunk.text:
        bonus += 0.12
        signals.append("pledge_disclosure")
    if "出口许可" in query and chunk.source_classification in {
        "government_or_regulator",
        "government_or_industry_primary",
    }:
        bonus += 0.10
        signals.append("authoritative_policy_source")
    if "合同" in query and "合同" in Path(chunk.source_path).name:
        bonus += 0.15
        signals.append("document_title_match")
    if (
        any(term in query for term in ("分红", "现金红利", "权益分派"))
        and "权益分派" in Path(chunk.source_path).name
    ):
        bonus += 0.24
        signals.append("dividend_announcement")
    if (
        any(term in query for term in ("图", "图表", "那张", "直方图"))
        and chunk.modality == "image"
    ):
        bonus += 0.30
        signals.append("image_requested")
    if "美银" in query and "美银" in chunk.source_path:
        bonus += 0.20
        signals.append("named_image_source")
    if chunk.sheet and any(term in query for term in ("价格", "锗价", "铟价", "价格表")):
        metal_match = ("锗价" in query and "锗价" in chunk.sheet) or (
            "铟价" in query and "铟价" in chunk.sheet
        )
        if metal_match:
            bonus += 0.26
            signals.append("price_sheet_match")
    return bonus, signals


def _requires_realized_period(query: str) -> bool:
    """Whether a dated question explicitly asks for already disclosed facts."""

    return any(
        term in query
        for term in (
            "实际",
            "真实",
            "已经披露",
            "已披露",
            "实现的",
            "实现净利润",
            "实现现金流",
        )
    )


def _requested_period(query: str) -> tuple[str, str] | None:
    upper = query.upper()
    if "H2" in upper or "下半年" in query:
        return "H2", "下半年"
    if "Q1" in upper or any(term in query for term in ("一季度", "第一季度", "一季报")):
        return "Q1", "第一季度"
    if "Q2" in upper or "第二季度" in query:
        return "Q2", "第二季度"
    if "H1" in upper or any(term in query for term in ("半年度", "半年", "半年报")):
        return "H1", "半年度"
    if "Q3" in upper or any(term in query for term in ("三季度", "第三季度", "三季报")):
        return "Q3", "第三季度"
    if "Q4" in upper or "第四季度" in query:
        return "Q4", "第四季度"
    if "FY" in upper or any(term in query for term in ("年度报告", "年报")):
        return "FY", "年度"
    return None


def _matches_requested_period(chunk: CorpusChunk, period: str | None, *, realized: bool) -> bool:
    if period is None:
        return True
    name = Path(chunk.source_path).name
    if period == "Q1":
        return "一季度" in name or "第一季度" in name
    if period in {"Q2", "H1"}:
        return "半年度报告" in name if realized else ("半年度" in name or "半年" in name)
    if period == "H2":
        return False
    if period == "Q3":
        return "三季度" in name or "第三季度" in name
    if period in {"Q4", "FY"}:
        if realized:
            return chunk.source_type == "annual_report" or "年度报告" in name
        return "年度" in name or "年报" in name
    return True


def _chunk_consolidation_scope(chunk: CorpusChunk) -> str:
    """Infer only explicitly labelled statement scope; unknown stays unknown."""

    scope_text = " ".join(filter(None, (chunk.heading, chunk.locator, chunk.text[:240])))
    if "母公司" in scope_text:
        return "parent_company"
    if "子公司" in scope_text:
        return "subsidiary"
    if any(term in scope_text for term in ("分部", "业务板块", "产品线")):
        return "segment"
    if "合并" in scope_text:
        return "consolidated"
    return "unknown"


def _validate_index_content(
    payload_fingerprint: str,
    documents: list[SourceDocument],
    elements: list[DocumentElement],
    chunks: list[CorpusChunk],
    registry_sha256: str | None = None,
) -> None:
    """Reject corrupted derived content before it can masquerade as source evidence."""

    fingerprint_rows = [
        f"{item.source_path}:{item.document_sha256}:{item.auxiliary_sha256 or ''}"
        for item in documents
    ]
    if registry_sha256:
        fingerprint_rows.insert(0, f"corpus_registry.v1.json:{registry_sha256}")
    expected_fingerprint = _sha256_bytes("\n".join(fingerprint_rows).encode("utf-8"))
    if documents and expected_fingerprint != payload_fingerprint:
        raise ValueError("索引内容完整性校验失败：语料清单指纹不一致，请重建索引。")
    documents_by_id = {item.document_id: item for item in documents}
    if len(documents_by_id) != len(documents):
        raise ValueError("索引内容完整性校验失败：文档 ID 冲突，请重建索引。")
    elements_by_id = {item.element_id: item for item in elements}
    if len(elements_by_id) != len(elements):
        raise ValueError("索引内容完整性校验失败：元素 ID 冲突，请重建索引。")
    for element in elements:
        document = documents_by_id.get(element.document_id)
        normalized = _normalize_text(element.text)
        expected_element_id = (
            "element-"
            + _sha256_bytes(
                (
                    f"{element.document_id}|{element.kind}|{element.locator}|"
                    f"{_sha256_bytes(normalized.encode('utf-8'))}"
                ).encode()
            )[:20]
        )
        if (
            document is None
            or element.document_sha256 != document.document_sha256
            or element.source_path != document.source_path
            or element.content_sha256 != _sha256_bytes(normalized.encode("utf-8"))
            or element.element_id != expected_element_id
        ):
            raise ValueError("索引内容完整性校验失败：元素与原始文档不一致，请重建索引。")
    chunk_ids: set[str] = set()
    for chunk in chunks:
        if chunk.chunk_id in chunk_ids:
            raise ValueError("索引内容完整性校验失败：chunk ID 冲突，请重建索引。")
        chunk_ids.add(chunk.chunk_id)
        normalized = _normalize_text(chunk.text)
        element = elements_by_id.get(chunk.element_id or "")
        if (
            chunk.content_sha256 != _sha256_bytes(normalized.encode("utf-8"))
            or element is None
            or normalized not in _normalize_text(element.text)
            or chunk.document_id != element.document_id
            or chunk.document_sha256 != element.document_sha256
            or chunk.source_path != element.source_path
            or chunk.locator != element.locator
        ):
            raise ValueError("索引内容完整性校验失败：chunk 与来源元素不一致，请重建索引。")


def _make_element_chunk(element: DocumentElement, text: str, ordinal: int) -> CorpusChunk:
    """Convert one canonical document element into a retrieval chunk."""

    normalized = _normalize_text(text)
    content_sha256 = _sha256_bytes(normalized.encode("utf-8"))
    stable_key = f"{element.element_id}|{ordinal}|{content_sha256}"
    return CorpusChunk(
        chunk_id="chunk-" + _sha256_bytes(stable_key.encode("utf-8"))[:20],
        element_id=element.element_id,
        document_id=element.document_id,
        modality=element.kind,
        source_path=element.source_path,
        source_type=element.source_type,
        source_classification=element.source_classification,
        issuer=element.issuer,
        period_year=element.period_year,
        page=element.page,
        heading=element.heading,
        sheet=element.sheet,
        table_id=element.table_id,
        cell_range=element.cell_range,
        locator=element.locator,
        text=normalized,
        document_sha256=element.document_sha256,
        content_sha256=content_sha256,
        parser=element.parser,
    )


class CorpusIndex:
    """Deep retrieval module hiding parsing, ranking and evidence bookkeeping."""

    def __init__(
        self,
        corpus_root: Path,
        corpus_fingerprint: str,
        chunks: list[CorpusChunk],
        documents: list[SourceDocument] | None = None,
        elements: list[DocumentElement] | None = None,
    ):
        self.corpus_root = Path(corpus_root)
        self.corpus_fingerprint = corpus_fingerprint
        self.chunks = chunks
        self.documents = documents or []
        self.elements = elements or []
        self._by_id = {item.chunk_id: item for item in chunks}
        self._elements_by_id = {item.element_id: item for item in self.elements}

    @classmethod
    def build(
        cls,
        corpus_root: Path,
        index_path: Path,
        *,
        include_directories: Sequence[str] = DEFAULT_SOURCE_DIRECTORIES,
        max_chars: int = 900,
        overlap: int = 120,
    ) -> CorpusBuildReport:
        """Parse controlled sources and persist a deterministic versioned index."""

        corpus_root = Path(corpus_root).resolve()
        index_path = Path(index_path)
        package = DocumentPackage.from_directory(
            corpus_root,
            include_directories=include_directories,
        )
        chunks: list[CorpusChunk] = []
        for element in package.elements:
            windows = (
                [element.text]
                if element.kind == "table"
                else list(_text_windows(element.text, max_chars=max_chars, overlap=overlap))
            )
            chunks.extend(
                _make_element_chunk(element, window, ordinal)
                for ordinal, window in enumerate(windows, start=1)
            )
        skipped = [
            SkippedDocument(
                source_path=document.source_path,
                reason=document.gap_reason or "未提取到可索引内容。",
            )
            for document in package.documents
            if document.status != "indexed"
        ]
        fingerprint = package.corpus_fingerprint
        payload = {
            "schema_version": INDEX_SCHEMA_VERSION,
            "corpus_fingerprint": fingerprint,
            "registry_sha256": package.registry_sha256,
            "documents": [item.model_dump(mode="json") for item in package.documents],
            "elements": [item.model_dump(mode="json") for item in package.elements],
            "skipped_documents": [item.model_dump(mode="json") for item in skipped],
            "chunks": [item.model_dump(mode="json") for item in chunks],
        }
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        return CorpusBuildReport(
            corpus_fingerprint=fingerprint,
            document_count=len(package.documents),
            indexed_document_count=sum(
                document.status == "indexed" for document in package.documents
            ),
            needs_ocr_document_count=sum(
                document.status == "needs_ocr" for document in package.documents
            ),
            text_element_count=sum(element.kind == "text" for element in package.elements),
            table_element_count=sum(element.kind == "table" for element in package.elements),
            image_element_count=sum(element.kind == "image" for element in package.elements),
            chunk_count=len(chunks),
            skipped_documents=skipped,
            index_path=str(index_path),
        )

    @classmethod
    def load(cls, index_path: Path, corpus_root: Path) -> CorpusIndex:
        """Load an index and reject it when any controlled source has changed."""

        payload = json.loads(Path(index_path).read_text(encoding="utf-8"))
        if payload.get("schema_version") not in {1, INDEX_SCHEMA_VERSION}:
            raise ValueError("不支持的受控语料索引版本，请重新执行 corpus-index。")
        resolved_root = Path(corpus_root).resolve()
        document_records = payload.get("documents", [])
        documents = (
            [SourceDocument.model_validate(item) for item in document_records]
            if document_records and isinstance(document_records[0], dict)
            else []
        )
        elements = [DocumentElement.model_validate(item) for item in payload.get("elements", [])]
        if documents:
            package = DocumentPackage(
                corpus_fingerprint=payload["corpus_fingerprint"],
                corpus_root=str(resolved_root),
                registry_sha256=payload.get("registry_sha256"),
                documents=documents,
                elements=elements,
            )
            stale = package.stale_sources(resolved_root)
        else:
            stale = []
            for record in document_records:
                relative, expected_hash = record.rsplit(":", 1)
                source_path = (resolved_root / relative).resolve()
                if not source_path.is_relative_to(resolved_root) or not source_path.is_file():
                    stale.append(relative)
                    continue
                if _sha256_bytes(source_path.read_bytes()) != expected_hash:
                    stale.append(relative)
        if stale:
            raise ValueError(
                "受控语料索引已过期；以下来源已变化或缺失，请重新执行 corpus-index："
                + "、".join(stale[:5])
            )
        chunks = [CorpusChunk.model_validate(item) for item in payload.get("chunks", [])]
        if documents:
            _validate_index_content(
                payload["corpus_fingerprint"],
                documents,
                elements,
                chunks,
                payload.get("registry_sha256"),
            )
        return cls(resolved_root, payload["corpus_fingerprint"], chunks, documents, elements)

    def fetch(self, chunk_id: str) -> CorpusChunk:
        """Return one exact indexed chunk or raise a descriptive ``KeyError``."""

        try:
            return self._by_id[chunk_id]
        except KeyError as exc:
            raise KeyError(f"unknown corpus chunk: {chunk_id}") from exc

    def fetch_element(self, element_id: str | None) -> DocumentElement:
        """Return the complete source element behind a retrieval hit."""

        if not element_id:
            raise KeyError("legacy corpus chunk has no document element identity")
        try:
            return self._elements_by_id[element_id]
        except KeyError as exc:
            raise KeyError(f"unknown document element: {element_id}") from exc

    def search(self, query: str | CorpusQuery) -> SearchResponse:
        """Return ranked evidence candidates or an explicit source-data gap."""

        request = CorpusQuery(query=query) if isinstance(query, str) else query
        requested_year = request.period_year
        if requested_year is None:
            match = re.search(r"20\d{2}", request.query)
            requested_year = int(match.group()) if match else None
        requires_realized_period = _requires_realized_period(request.query)
        requested_period = _requested_period(request.query)
        requested_period_code = requested_period[0] if requested_period else None
        effective_period_basis = request.period_basis
        if effective_period_basis == "unknown":
            explicit_single_period = "单季度" in request.query or (
                requested_period_code in {"Q2", "Q3", "Q4"}
                and "累计" not in request.query
                and "季报" not in request.query
                and "披露" not in request.query
                and "报告" not in request.query
                and "实际" not in request.query
            )
            if explicit_single_period:
                effective_period_basis = "single_period"
        single_period_requires_calculation = (
            effective_period_basis == "single_period"
            and requested_period_code in {"Q2", "Q3", "Q4", "H2"}
        )
        if single_period_requires_calculation:
            requested_label = f"{requested_year}年" if requested_year is not None else ""
            return SearchResponse(
                query=request.query,
                corpus_fingerprint=self.corpus_fingerprint,
                retrieval_method=_retrieval_method(request.retrieval_profile),
                hits=[],
                status="no_answer",
                no_answer=True,
                gap_reason=(
                    f"{requested_label}单季度/下半年值不能由累计财报直接冒充；"
                    "请调用确定性期间换算工具后再引用。"
                ),
            )
        candidates = [
            chunk
            for chunk in self.chunks
            if (request.issuer is None or chunk.issuer == request.issuer)
            and (
                requested_year is None
                or (chunk.period_year is None and not requires_realized_period)
                or chunk.period_year == requested_year
            )
            and (not request.source_types or chunk.source_type in request.source_types)
            and (
                request.consolidation_scope == "unknown"
                or _chunk_consolidation_scope(chunk) == request.consolidation_scope
            )
            and _matches_requested_period(
                chunk,
                requested_period_code,
                realized=requires_realized_period,
            )
        ]
        if not candidates:
            filters = []
            if requested_year is not None:
                filters.append(f"{requested_year}年")
            if request.issuer:
                filters.append(request.issuer)
            if request.source_types:
                filters.append("/".join(request.source_types))
            if requested_period:
                filters.append(requested_period[1])
            label = "、".join(filters) or "符合条件的"
            return SearchResponse(
                query=request.query,
                corpus_fingerprint=self.corpus_fingerprint,
                retrieval_method=_retrieval_method(request.retrieval_profile),
                hits=[],
                status="no_answer",
                missing_source_types=request.required_source_types,
                no_answer=True,
                gap_reason=f"受控语料索引中没有{label}材料，无法据此回答。",
            )

        query_tokens = _tokens(request.query)
        query_counts = Counter(query_tokens)
        documents = [_tokens(item.text) for item in candidates]
        document_frequencies = Counter(
            token for tokens in documents for token in set(tokens) if token in query_counts
        )
        average_length = sum(len(tokens) for tokens in documents) / max(1, len(documents))
        raw_bm25 = []
        for tokens in documents:
            counts = Counter(tokens)
            score = 0.0
            for token, query_frequency in query_counts.items():
                frequency = counts.get(token, 0)
                if not frequency:
                    continue
                document_frequency = document_frequencies.get(token, 0)
                inverse_frequency = math.log(
                    1 + (len(documents) - document_frequency + 0.5) / (document_frequency + 0.5)
                )
                denominator = frequency + 1.5 * (
                    1 - 0.75 + 0.75 * len(tokens) / max(1.0, average_length)
                )
                score += query_frequency * inverse_frequency * frequency * 2.5 / denominator
            raw_bm25.append(score)
        maximum_bm25 = max(raw_bm25, default=0.0)
        query_vector = _ngrams(request.query)
        query_semantic = _semantic_features(request.query)
        unique_query_tokens = set(query_tokens)
        ranked = []
        for chunk, tokens, bm25 in zip(candidates, documents, raw_bm25, strict=True):
            bm25_score = bm25 / maximum_bm25 if maximum_bm25 else 0.0
            vector_score = _cosine(query_vector, _ngrams(chunk.text))
            semantic_score = _cosine(query_semantic, _semantic_features(chunk.text))
            coverage = (
                len(unique_query_tokens.intersection(tokens)) / len(unique_query_tokens)
                if unique_query_tokens
                else 0.0
            )
            if request.retrieval_profile == "local_semantic_candidate":
                hybrid = (
                    0.45 * bm25_score
                    + 0.20 * vector_score
                    + 0.25 * semantic_score
                    + 0.10 * coverage
                )
            else:
                hybrid = 0.55 * bm25_score + 0.35 * vector_score + 0.10 * coverage
            authority = {
                "government_or_regulator": 1.0,
                "issuer_disclosure": 0.95,
                "government_or_industry_primary": 0.95,
                "third_party_research": 0.70,
            }.get(chunk.source_classification, 0.60)
            bonus, signals = _rerank_bonus(request.query, chunk)
            rerank = min(1.0, 0.90 * hybrid + 0.10 * authority + bonus)
            ranked.append(
                (rerank, hybrid, bm25_score, vector_score, semantic_score, signals, chunk)
            )
        ranked.sort(key=lambda item: (-item[0], item[6].chunk_id))
        qualified = [item for item in ranked if item[0] >= request.min_score]
        selected = []
        selected_ids = set()
        selected_locations = set()
        missing_source_types = []
        for source_type in dict.fromkeys(request.required_source_types):
            match = next(
                (item for item in qualified if item[6].source_type == source_type),
                None,
            )
            if match is None:
                missing_source_types.append(source_type)
                continue
            selected.append(match)
            selected_ids.add(match[6].chunk_id)
            selected_locations.add(
                (match[6].source_path, match[6].page, match[6].sheet, match[6].cell_range)
            )
        for item in qualified:
            if len(selected) >= request.top_k:
                break
            location = (
                item[6].source_path,
                item[6].page,
                item[6].sheet,
                item[6].cell_range,
            )
            if item[6].chunk_id not in selected_ids and location not in selected_locations:
                selected.append(item)
                selected_ids.add(item[6].chunk_id)
                selected_locations.add(location)
        for item in qualified:
            if len(selected) >= request.top_k:
                break
            if item[6].chunk_id not in selected_ids:
                selected.append(item)
                selected_ids.add(item[6].chunk_id)
        hits = [
            SearchHit(
                chunk_id=chunk.chunk_id,
                element_id=chunk.element_id,
                document_id=chunk.document_id,
                modality=chunk.modality,
                source_path=chunk.source_path,
                source_type=chunk.source_type,
                source_classification=chunk.source_classification,
                issuer=chunk.issuer,
                period_year=chunk.period_year,
                page=chunk.page,
                sheet=chunk.sheet,
                table_id=chunk.table_id,
                cell_range=chunk.cell_range,
                locator=chunk.locator,
                excerpt=chunk.text[:500],
                document_sha256=chunk.document_sha256,
                content_sha256=chunk.content_sha256,
                bm25_score=round(bm25_score, 6),
                vector_score=round(vector_score, 6),
                semantic_score=round(semantic_score, 6),
                hybrid_score=round(hybrid, 6),
                rerank_score=round(rerank, 6),
                rerank_signals=signals,
            )
            for rerank, hybrid, bm25_score, vector_score, semantic_score, signals, chunk in selected[
                : request.top_k
            ]
        ]
        status: Literal["complete", "partial", "no_answer"] = (
            "no_answer" if not hits else ("partial" if missing_source_types else "complete")
        )
        gap_reason = None
        if not hits:
            gap_reason = "候选材料相关性低于阈值；为避免无证据回答，本次明确返回缺口。"
        elif missing_source_types:
            gap_reason = "缺少必需来源类型：" + "、".join(missing_source_types)
        return SearchResponse(
            query=request.query,
            corpus_fingerprint=self.corpus_fingerprint,
            retrieval_method=_retrieval_method(request.retrieval_profile),
            hits=hits,
            status=status,
            missing_source_types=missing_source_types,
            no_answer=not hits,
            gap_reason=gap_reason,
        )


def main() -> int:
    """Build the project index from the 30-source controlled corpus slice."""

    from config import settings

    index_path = Path(settings.DATA_DIR) / "corpus_index.v2.json"
    report = CorpusIndex.build(Path(settings.DATA_DIR), index_path)
    print(
        f"[完成] 文档={report.document_count}（已索引={report.indexed_document_count}，"
        f"待OCR={report.needs_ocr_document_count}），正文={report.text_element_count}，"
        f"表格={report.table_element_count}，切块={report.chunk_count}，"
        f"fingerprint={report.corpus_fingerprint[:12]}"
    )
    print(f"[产物] {index_path}")
    for skipped in report.skipped_documents:
        print(f"[缺口] {skipped.source_path}: {skipped.reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
