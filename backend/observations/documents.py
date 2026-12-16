"""Extract visible text from public PDF attachments."""
from urllib.parse import unquote, urlsplit

import pymupdf

from backend.observations.web import SourceError


def is_pdf_link(url: str) -> bool:
    parts = urlsplit(url)
    return ".pdf" in unquote(parts.path).lower() or "application/pdf" in unquote(parts.query).lower() or ".pdf" in unquote(parts.query).lower()


def pdf_text(content: bytes) -> str:
    if not content.startswith(b"%PDF-"):
        raise SourceError("附件未返回 PDF 文件")
    try:
        with pymupdf.open(stream=content, filetype="pdf") as document:
            if document.needs_pass:
                raise SourceError("PDF 需要密码")
            text = "\n\n".join(page.get_text(sort=True).strip() for page in document.pages(0, min(50, document.page_count)))
            if not text.strip():
                raise SourceError("PDF 没有可提取的文字层")
            return text[:40_000]
    except (pymupdf.FileDataError, RuntimeError, ValueError) as exc:
        if isinstance(exc, SourceError):
            raise
        raise SourceError("无法提取 PDF 的文字") from exc
