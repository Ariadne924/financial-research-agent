# -*- coding: utf-8 -*-
"""PDF 解析 Tool。

pdfplumber 主（文本 + 表格），PyMuPDF 兜底（纯文本）；扫描件自动识别。
输出 ParsedPdf：页级文本 + 表格 + 是否扫描件。全程无 LLM，确定性可复现。
"""

from dataclasses import dataclass, field
from typing import List, Optional

MIN_TEXT_CHARS = 200  # 整份 PDF 文本量低于此阈值判定为扫描件（需 OCR）


@dataclass
class PdfPage:
    num: int  # 1-based 页码
    text: str  # 页文本
    tables: List[list] = field(default_factory=list)  # 页表格（单元格列表）


@dataclass
class ParsedPdf:
    path: str
    pages: List[PdfPage]
    is_scan: bool
    full_text: str
    parser: str = "pdfplumber"

    def find_page(self, keyword: str, start: int = 0) -> Optional[int]:
        """返回包含关键词的页码（1-based），找不到返回 None。"""
        for p in self.pages[start:]:
            if keyword in p.text:
                return p.num
        return None

    def page(self, num: int) -> Optional[PdfPage]:
        """按 1-based 页码取页。"""
        return self.pages[num - 1] if 0 < num <= len(self.pages) else None


def parse_pdf(path) -> ParsedPdf:
    """解析 PDF。优先 pdfplumber，失败回退 PyMuPDF。"""
    path = str(path)
    try:
        return _parse_pdfplumber(path)
    except Exception:
        return _parse_pymupdf(path)


def _parse_pdfplumber(path: str) -> ParsedPdf:
    import pdfplumber

    pages: List[PdfPage] = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            try:
                tables = [t for t in (page.extract_tables() or []) if t]
            except Exception:
                tables = []
            pages.append(PdfPage(num=i, text=text, tables=tables))
    full = "\n".join(p.text for p in pages)
    return ParsedPdf(
        path=path, pages=pages, is_scan=len(full.strip()) < MIN_TEXT_CHARS, full_text=full
    )


def _parse_pymupdf(path: str) -> ParsedPdf:
    import pymupdf

    doc = pymupdf.open(path)
    pages: List[PdfPage] = []
    for i, page in enumerate(doc, start=1):
        text = page.get_text() or ""
        pages.append(PdfPage(num=i, text=text))
    full = "\n".join(p.text for p in pages)
    doc.close()
    return ParsedPdf(
        path=path,
        pages=pages,
        is_scan=len(full.strip()) < MIN_TEXT_CHARS,
        full_text=full,
        parser="pymupdf",
    )
