"""Versioned source package for text, table and image evidence.

``DocumentPackage`` is the ingestion seam for the controlled corpus.  Callers
give it a source directory and receive immutable, source-located elements.  The
implementation may use different parser adapters, but downstream retrieval
only depends on this contract.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Literal

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field

from tools.corpus_registry import (
    DEFAULT_REGISTRY_FILENAME,
    CorpusRegistry,
)
from tools.pdf_parser import parse_pdf

PACKAGE_SCHEMA_VERSION = 1
DEFAULT_SOURCE_DIRECTORIES = (
    "01_annual_reports",
    "02_interim_reports",
    "03_announcements",
    "04_research_reports",
    "05_comparable",
    "06_price_data",
    "07_policy",
    "09_images",
    "11_external_sources",
)
SUPPORTED_SUFFIXES = {".pdf", ".md", ".txt", ".xlsx", ".png", ".jpg", ".jpeg"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}


class SourceDocument(BaseModel):
    """Immutable manifest row for one controlled source file."""

    document_id: str
    source_path: str
    source_type: str
    source_classification: str
    issuer: str | None = None
    period_year: int | None = Field(default=None, ge=2000, le=2100)
    media_type: str
    document_sha256: str = Field(min_length=64, max_length=64)
    parser: str
    status: Literal["indexed", "needs_ocr", "skipped"]
    element_count: int = Field(ge=0)
    page_count: int | None = Field(default=None, ge=0)
    gap_reason: str | None = None
    auxiliary_path: str | None = None
    auxiliary_sha256: str | None = Field(default=None, min_length=64, max_length=64)


class DocumentElement(BaseModel):
    """Smallest source-located text, table or image evidence element."""

    element_id: str
    document_id: str
    kind: Literal["text", "table", "image"]
    source_path: str
    source_type: str
    source_classification: str
    issuer: str | None = None
    period_year: int | None = Field(default=None, ge=2000, le=2100)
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


class DocumentPackage(BaseModel):
    """Versioned controlled-source package consumed by retrieval adapters.

    Invariants:
    - every element belongs to exactly one manifest document;
    - every element has a human-readable source locator and content fingerprint;
    - ``load`` rejects packages whose source files changed after ingestion.
    """

    schema_version: Literal[1] = PACKAGE_SCHEMA_VERSION
    corpus_fingerprint: str = Field(min_length=64, max_length=64)
    corpus_root: str
    registry_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    documents: list[SourceDocument] = Field(default_factory=list)
    elements: list[DocumentElement] = Field(default_factory=list)

    @classmethod
    def from_directory(
        cls,
        corpus_root: Path,
        *,
        include_directories: Sequence[str] = DEFAULT_SOURCE_DIRECTORIES,
        max_excel_rows: int = 200,
    ) -> DocumentPackage:
        """Ingest supported files into one deterministic document package.

        ``max_excel_rows`` limits each spreadsheet evidence element while
        preserving an exact cell range, so very large sheets remain searchable.
        Unsupported or unparseable sources are represented in the manifest with
        an explicit gap instead of being silently discarded.
        """

        root = Path(corpus_root).resolve()
        registry_path = root / DEFAULT_REGISTRY_FILENAME
        issuer_registry = CorpusRegistry.load_optional(root)
        registry_sha256 = (
            _sha256_bytes(registry_path.read_bytes()) if registry_path.is_file() else None
        )
        files = sorted(
            path
            for directory in include_directories
            for path in (root / directory).rglob("*")
            if path.is_file()
            and path.suffix.lower() in SUPPORTED_SUFFIXES
            and not path.name.endswith(".ocr.txt")
        )
        documents: list[SourceDocument] = []
        elements: list[DocumentElement] = []
        document_fingerprints: list[str] = (
            [f"{DEFAULT_REGISTRY_FILENAME}:{registry_sha256}"] if registry_sha256 else []
        )
        for path in files:
            relative = path.relative_to(root).as_posix()
            document_sha256 = _sha256_bytes(path.read_bytes())
            sidecar = path.with_suffix(path.suffix + ".ocr.txt")
            auxiliary_path = sidecar.relative_to(root).as_posix() if sidecar.is_file() else None
            auxiliary_sha256 = _sha256_bytes(sidecar.read_bytes()) if sidecar.is_file() else None
            document_fingerprints.append(f"{relative}:{document_sha256}:{auxiliary_sha256 or ''}")
            source_type, classification, issuer, year = source_metadata(
                relative,
                issuer_registry=issuer_registry,
            )
            document_id = (
                "doc-" + _sha256_text(f"{relative}|{document_sha256}|{auxiliary_sha256 or ''}")[:20]
            )
            parser = "unavailable"
            status: Literal["indexed", "needs_ocr", "skipped"] = "skipped"
            gap_reason = None
            page_count = None
            parsed_elements: list[DocumentElement] = []
            try:
                if path.suffix.lower() == ".pdf":
                    parsed_elements, parser, page_count, needs_ocr = _parse_pdf_elements(
                        path=path,
                        relative=relative,
                        document_id=document_id,
                        document_sha256=document_sha256,
                    )
                    status = "needs_ocr" if needs_ocr else "indexed"
                    if needs_ocr:
                        gap_reason = "扫描件或文本层不足，需要经验证的本地 OCR 适配器。"
                elif path.suffix.lower() == ".xlsx":
                    parsed_elements = _parse_workbook_elements(
                        path=path,
                        relative=relative,
                        document_id=document_id,
                        document_sha256=document_sha256,
                        max_rows=max_excel_rows,
                    )
                    parser = "openpyxl"
                    status = "indexed" if parsed_elements else "skipped"
                elif path.suffix.lower() in IMAGE_SUFFIXES:
                    if sidecar.is_file():
                        recognized_text = sidecar.read_text(encoding="utf-8-sig").strip()
                        parser = "verified-ocr-sidecar-v1"
                        if recognized_text:
                            parsed_elements = [
                                _element(
                                    document_id=document_id,
                                    kind="image",
                                    relative=relative,
                                    text=recognized_text,
                                    document_sha256=document_sha256,
                                    parser=parser,
                                    locator="图片文字识别（人工复核 sidecar）",
                                )
                            ]
                            status = "indexed"
                        else:
                            status = "needs_ocr"
                            gap_reason = "OCR sidecar 为空，不能作为文本事实证据。"
                    else:
                        parser = "image-metadata"
                        status = "needs_ocr"
                        gap_reason = "图片尚未经过本地 OCR，不能作为文本事实证据。"
                else:
                    parsed_elements = _parse_text_elements(
                        path=path,
                        relative=relative,
                        document_id=document_id,
                        document_sha256=document_sha256,
                    )
                    parser = "markdown" if path.suffix.lower() == ".md" else "text"
                    status = "indexed" if parsed_elements else "skipped"
            except (OSError, UnicodeError, ValueError) as exc:
                gap_reason = f"解析失败：{type(exc).__name__}: {exc}"
                status = "skipped"
            if issuer is not None:
                parsed_elements = [
                    item.model_copy(update={"issuer": issuer}) for item in parsed_elements
                ]
            if not parsed_elements and gap_reason is None:
                gap_reason = "未提取到可索引内容。"
            elements.extend(parsed_elements)
            documents.append(
                SourceDocument(
                    document_id=document_id,
                    source_path=relative,
                    source_type=source_type,
                    source_classification=classification,
                    issuer=issuer,
                    period_year=year,
                    media_type=_media_type(path.suffix.lower()),
                    document_sha256=document_sha256,
                    parser=parser,
                    status=status,
                    element_count=len(parsed_elements),
                    page_count=page_count,
                    gap_reason=gap_reason,
                    auxiliary_path=auxiliary_path,
                    auxiliary_sha256=auxiliary_sha256,
                )
            )
        fingerprint = _sha256_text("\n".join(document_fingerprints))
        return cls(
            corpus_fingerprint=fingerprint,
            corpus_root=str(root),
            registry_sha256=registry_sha256,
            documents=documents,
            elements=elements,
        )

    def save(self, path: Path) -> None:
        """Persist this package as deterministic, human-inspectable JSON."""

        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.model_dump_json(indent=2), encoding="utf-8")

    def stale_sources(self, corpus_root: Path) -> list[str]:
        """Return changed, missing, or out-of-root primary and auxiliary sources."""

        root = Path(corpus_root).resolve()
        stale = []
        if self.registry_sha256:
            registry_path = root / DEFAULT_REGISTRY_FILENAME
            if (
                not registry_path.is_file()
                or _sha256_bytes(registry_path.read_bytes()) != self.registry_sha256
            ):
                stale.append(DEFAULT_REGISTRY_FILENAME)
        for document in self.documents:
            source = (root / document.source_path).resolve()
            if not source.is_relative_to(root) or not source.is_file():
                stale.append(document.source_path)
                continue
            if _sha256_bytes(source.read_bytes()) != document.document_sha256:
                stale.append(document.source_path)
                continue
            if document.auxiliary_path:
                auxiliary = (root / document.auxiliary_path).resolve()
                if (
                    not auxiliary.is_relative_to(root)
                    or not auxiliary.is_file()
                    or _sha256_bytes(auxiliary.read_bytes()) != document.auxiliary_sha256
                ):
                    stale.append(document.auxiliary_path)
        return stale

    @classmethod
    def load(cls, path: Path, corpus_root: Path) -> DocumentPackage:
        """Load a package and reject it when any manifest source is stale."""

        package = cls.model_validate_json(Path(path).read_text(encoding="utf-8"))
        root = Path(corpus_root).resolve()
        stale = package.stale_sources(root)
        if stale:
            if DEFAULT_REGISTRY_FILENAME in stale:
                raise ValueError("公司注册表已变化，请重新入库并重建受控语料索引。")
            raise ValueError(
                "文档包已过期；以下来源已变化或缺失，请重新入库：" + "、".join(stale[:5])
            )
        package.corpus_root = str(root)
        return package


def source_metadata(
    relative: str,
    *,
    issuer_registry: CorpusRegistry | None = None,
) -> tuple[str, str, str | None, int | None]:
    """Infer stable source metadata from the controlled corpus layout."""

    directory = relative.split("/", 1)[0]
    source_types = {
        "01_annual_reports": "annual_report",
        "02_interim_reports": "interim_report",
        "03_announcements": "announcement",
        "04_research_reports": "broker_research",
        "05_comparable": "comparable_disclosure",
        "06_price_data": "market_data",
        "07_policy": "policy",
        "09_images": "image_evidence",
        "11_external_sources": "external_primary",
    }
    classifications = {
        "annual_report": "issuer_disclosure",
        "interim_report": "issuer_disclosure",
        "announcement": "issuer_disclosure",
        "broker_research": "third_party_research",
        "comparable_disclosure": "issuer_disclosure",
        "market_data": "controlled_market_snapshot",
        "policy": "government_or_regulator",
        "image_evidence": "controlled_image",
        "external_primary": "government_or_industry_primary",
    }
    source_type = source_types.get(directory, "controlled_source")
    classification = classifications.get(source_type, "controlled_source")
    name = Path(relative).name
    registered_issuer = issuer_registry.match_text(name) if issuer_registry is not None else None
    issuer = registered_issuer.name if registered_issuer is not None else None
    year_match = re.search(r"20\d{2}", name)
    year = int(year_match.group()) if year_match else None
    return source_type, classification, issuer, year


def _sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _sha256_text(text: str) -> str:
    return _sha256_bytes(text.encode("utf-8"))


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\u3000", " ")).strip()


def _element(
    *,
    document_id: str,
    kind: Literal["text", "table", "image"],
    relative: str,
    text: str,
    document_sha256: str,
    parser: str,
    locator: str,
    page: int | None = None,
    heading: str | None = None,
    sheet: str | None = None,
    table_id: str | None = None,
    cell_range: str | None = None,
) -> DocumentElement:
    source_type, classification, issuer, year = source_metadata(relative)
    normalized = _normalize_text(text)
    content_sha256 = _sha256_text(normalized)
    element_id = "element-" + _sha256_text(f"{document_id}|{kind}|{locator}|{content_sha256}")[:20]
    return DocumentElement(
        element_id=element_id,
        document_id=document_id,
        kind=kind,
        source_path=relative,
        source_type=source_type,
        source_classification=classification,
        issuer=issuer,
        period_year=year,
        page=page,
        heading=heading,
        sheet=sheet,
        table_id=table_id,
        cell_range=cell_range,
        locator=locator,
        text=normalized,
        document_sha256=document_sha256,
        content_sha256=content_sha256,
        parser=parser,
    )


def _markdown_sections(text: str) -> Iterable[tuple[str | None, str]]:
    heading = None
    body: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^#{1,6}\s+(.+?)\s*$", line)
        if match:
            if body:
                yield heading, "\n".join(body)
            heading = match.group(1).strip()
            body = []
        else:
            body.append(line)
    if body or heading:
        yield heading, "\n".join(body)


def _parse_text_elements(
    *, path: Path, relative: str, document_id: str, document_sha256: str
) -> list[DocumentElement]:
    raw = path.read_text(encoding="utf-8-sig")
    parser = "markdown" if path.suffix.lower() == ".md" else "text"
    elements = []
    for heading, body in _markdown_sections(raw):
        content = _normalize_text("\n".join(filter(None, (heading, body))))
        if not content:
            continue
        locator = f"章节：{heading or '正文'}"
        elements.append(
            _element(
                document_id=document_id,
                kind="text",
                relative=relative,
                text=content,
                document_sha256=document_sha256,
                parser=parser,
                heading=heading,
                locator=locator,
            )
        )
    return elements


def _parse_pdf_elements(
    *, path: Path, relative: str, document_id: str, document_sha256: str
) -> tuple[list[DocumentElement], str, int, bool]:
    parsed = parse_pdf(path, extract_tables=True)
    elements = []
    for page in parsed.pages:
        normalized_text = _normalize_text(page.text)
        if normalized_text:
            elements.append(
                _element(
                    document_id=document_id,
                    kind="text",
                    relative=relative,
                    text=normalized_text,
                    document_sha256=document_sha256,
                    parser=parsed.parser,
                    page=page.num,
                    locator=f"第 {page.num} 页",
                )
            )
        for table_number, table in enumerate(page.tables, start=1):
            text = _rows_to_text(table)
            if not text:
                continue
            table_id = f"p{page.num}-t{table_number}"
            elements.append(
                _element(
                    document_id=document_id,
                    kind="table",
                    relative=relative,
                    text=text,
                    document_sha256=document_sha256,
                    parser=parsed.parser,
                    page=page.num,
                    table_id=table_id,
                    locator=f"第 {page.num} 页；表格 {table_number}",
                )
            )
    return elements, parsed.parser, len(parsed.pages), parsed.is_scan


def _parse_workbook_elements(
    *,
    path: Path,
    relative: str,
    document_id: str,
    document_sha256: str,
    max_rows: int,
) -> list[DocumentElement]:
    if max_rows < 1:
        raise ValueError("max_excel_rows must be positive")
    workbook = load_workbook(path, read_only=True, data_only=False)
    elements = []
    try:
        for sheet in workbook.worksheets:
            rows = [list(row) for row in sheet.iter_rows(values_only=True)]
            while rows and all(value is None for value in rows[-1]):
                rows.pop()
            if not rows:
                continue
            max_column = max(
                (
                    index
                    for row in rows
                    for index, value in enumerate(row, start=1)
                    if value is not None
                ),
                default=0,
            )
            if not max_column:
                continue
            for start in range(0, len(rows), max_rows):
                block = [row[:max_column] for row in rows[start : start + max_rows]]
                text = _rows_to_text(block)
                if not text:
                    continue
                end_row = start + len(block)
                cell_range = f"A{start + 1}:{get_column_letter(max_column)}{end_row}"
                locator = f"工作表：{sheet.title}；单元格：{cell_range}"
                elements.append(
                    _element(
                        document_id=document_id,
                        kind="table",
                        relative=relative,
                        text=text,
                        document_sha256=document_sha256,
                        parser="openpyxl",
                        sheet=sheet.title,
                        table_id=f"{sheet.title}-{start + 1}-{end_row}",
                        cell_range=cell_range,
                        locator=locator,
                    )
                )
    finally:
        workbook.close()
    return elements


def _rows_to_text(rows: Iterable[Iterable[object]]) -> str:
    lines = []
    for row in rows:
        values = ["" if value is None else str(value).strip() for value in row]
        if any(values):
            lines.append(" | ".join(values))
    return "\n".join(lines)


def _media_type(suffix: str) -> str:
    return {
        ".pdf": "application/pdf",
        ".md": "text/markdown",
        ".txt": "text/plain",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
    }.get(suffix, "application/octet-stream")
