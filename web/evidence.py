"""Evidence location and rendering behind one controlled-corpus interface."""

from dataclasses import dataclass
from pathlib import Path

import pymupdf


class EvidenceError(RuntimeError):
    """Evidence cannot be resolved without overstating source precision."""


@dataclass(frozen=True)
class EvidenceRef:
    id: str
    path: str
    page: int | None = None
    locator: str | None = None
    title: str | None = None
    reliability: str = "primary"
    publisher: str | None = None
    published_at: str | None = None
    evidence_label: str = "fact_source_reported"
    confidence: str = "high"
    interest_status: str = "not_applicable"
    interest_disclosure: str | None = None


@dataclass(frozen=True)
class Claim:
    """A conclusion whose interpretation and supporting evidence stay explicit."""

    id: str
    text: str
    kind: str
    evidence_ids: tuple[str, ...]
    monitoring: str | None = None
    direction: str | None = None


@dataclass(frozen=True)
class ResolvedEvidence:
    ref: EvidenceRef
    absolute_path: Path
    precision: str
    location_label: str
    excerpt: str | None = None


class EvidenceStore:
    """Resolve references and render original PDF pages inside a corpus root."""

    def __init__(self, corpus_root: Path):
        self.corpus_root = Path(corpus_root).resolve()

    def _safe_path(self, relative_path: str) -> Path:
        candidate = (self.corpus_root / relative_path).resolve()
        if not candidate.is_relative_to(self.corpus_root):
            raise EvidenceError("证据路径超出受控语料范围。")
        if not candidate.is_file():
            raise EvidenceError(f"受控语料中不存在证据文件：{relative_path}")
        return candidate

    def resolve(self, ref: EvidenceRef) -> ResolvedEvidence:
        path = self._safe_path(ref.path)
        if path.suffix.lower() == ".pdf" and ref.page is not None:
            page_count = self._pdf_page_count(path)
            self._validate_page(ref.page, page_count)
            return ResolvedEvidence(ref, path, "page", f"第 {ref.page} 页")
        if path.suffix.lower() in {".md", ".markdown"} and ref.locator:
            excerpt = self._markdown_section(path, ref.locator)
            if excerpt:
                return ResolvedEvidence(ref, path, "section", f"章节：{ref.locator}", excerpt)
        label = "文件级定位"
        if ref.locator:
            label += f"（未精确匹配：{ref.locator}）"
        return ResolvedEvidence(ref, path, "file", label)

    def render_pdf_page(self, ref: EvidenceRef, scale: float = 1.45) -> bytes:
        path = self._safe_path(ref.path)
        if path.suffix.lower() != ".pdf" or ref.page is None:
            raise EvidenceError("只有带真实页码的 PDF 证据可以渲染原页。")
        document = pymupdf.open(path)
        try:
            self._validate_page(ref.page, len(document))
            page = document[ref.page - 1]
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            return pixmap.tobytes("png")
        finally:
            document.close()

    @staticmethod
    def _pdf_page_count(path: Path) -> int:
        document = pymupdf.open(path)
        try:
            return len(document)
        finally:
            document.close()

    @staticmethod
    def _validate_page(page: int, page_count: int) -> None:
        if page < 1 or page > page_count:
            raise EvidenceError(f"证据页码为 {page}，但该 PDF 只有 {page_count} 页。")

    @staticmethod
    def _markdown_section(path: Path, locator: str) -> str | None:
        lines = path.read_text(encoding="utf-8").splitlines()
        target = locator.strip().casefold()
        start = None
        level = None
        for index, line in enumerate(lines):
            stripped = line.strip()
            if not stripped.startswith("#"):
                continue
            hashes = len(stripped) - len(stripped.lstrip("#"))
            heading = stripped[hashes:].strip()
            if target in heading.casefold():
                start, level = index, hashes
                break
        if start is None:
            return None
        selected = [lines[start]]
        for line in lines[start + 1 :]:
            stripped = line.strip()
            if stripped.startswith("#"):
                hashes = len(stripped) - len(stripped.lstrip("#"))
                if hashes <= level:
                    break
            selected.append(line)
        excerpt = "\n".join(selected).strip()
        return excerpt or None
