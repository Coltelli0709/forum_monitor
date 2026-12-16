"""输出脚本：把帖子记录渲染成 Markdown 并落盘到 storage/<platform>/output/。

有文字的图片（OCR 结果非空）会在正文下方注明「图片提取文字：」并附上识别文本。
"""
from __future__ import annotations

from datetime import datetime
from hashlib import sha256
from uuid import uuid4
from pathlib import Path

from backend.core.bbcode import strip_bbcode
from backend.storage.library import ThreadLibrary
from backend.core.io_utils import append_jsonl, now_iso, slugify, write_text

DEFAULT_OCR_HEADING = "图片提取文字："
CAPTURE_VERSION = 2


def _fmt_ts(timestamp: int) -> str:
    if not timestamp:
        return ""
    try:
        return datetime.fromtimestamp(int(timestamp)).strftime("%Y-%m-%d %H:%M")
    except (ValueError, OSError, OverflowError):
        return ""


def render_markdown(record, settings: dict | None = None) -> str:
    settings = settings or {}
    output_cfg = settings.get("output") or {}
    ocr_heading = str(output_cfg.get("ocr_heading") or DEFAULT_OCR_HEADING)

    lines: list[str] = [f"# {record.subject or '(无标题)'}", ""]
    lines.append(f"- 平台：{record.platform.upper()}")
    if record.source_kind == "example":
        lines.append("- 来源：本地示例数据")
    if record.url:
        lines.append(f"- 链接：{record.url}")
    if record.summary_only:
        lines.append("- 采集范围：官网公开热帖标题")
    else:
        lines.append(f"- 楼主：{record.author or '未知'}")
    if record.postdate:
        lines.append(f"- 发帖时间：{_fmt_ts(record.postdate)}")
    if record.crawled_at:
        lines.append(f"- 抓取时间：{record.crawled_at}")
    lines.append("")

    for index, post in enumerate(record.posts):
        floor = f"{post.lou}楼" if post.lou >= 0 else f"#{index + 1}"
        lines.append(f"## {floor} · {post.author or '匿名'}")
        if post.postdate:
            lines.append("")
            lines.append(f"_{_fmt_ts(post.postdate)}_")
        lines.append("")

        text = strip_bbcode(post.content).strip()
        lines.append(text if text else "（无文字内容）")
        lines.append("")

        for image in post.images:
            ocr_text = (image.ocr_text or "").strip()
            if not ocr_text:
                continue
            lines.append(f"**{ocr_heading}**")
            lines.append("")
            lines.append(ocr_text)
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _destination(record, storage, date_str, previous):
    """Reuse only an unchanged, app-generated Markdown file in this collection."""
    if previous and previous.get("sha256"):
        path = ThreadLibrary(storage, record.platform).path_for(previous)
        if path and sha256(path.read_bytes()).hexdigest() == previous["sha256"]:
            return path
    slug = slugify(record.subject, max_len=40)
    path = storage.output_dir(record.platform, date_str) / f"{record.tid}_{slug}.md"
    if path.exists():
        # An old export without a fingerprint, or a manually edited note.
        return path.with_name(f"{path.stem}_{uuid4().hex[:8]}.md")
    return path


def export_thread(record, storage, settings: dict | None = None, *, previous=None,
                  source_replies=0, added_replies=0) -> Path:
    settings = settings or {}
    date_str = datetime.now().strftime("%Y-%m-%d")
    dest = _destination(record, storage, date_str, previous)
    previous = previous or {}
    markdown = render_markdown(record, settings)
    write_text(dest, markdown)

    images_ocr = sum(
        1 for post in record.posts for image in post.images if (image.ocr_text or "").strip()
    )
    index_entry = {
        "platform": record.platform,
        "tid": record.tid,
        "subject": record.subject,
        "author": record.author,
        "url": record.url,
        "kept_at": now_iso(),
        "output_path": str(dest),
        "posts": len(record.posts),
        "summary_only": record.summary_only,
        "source_kind": record.source_kind,
        "capture_version": CAPTURE_VERSION,
        "sha256": sha256(markdown.encode("utf-8")).hexdigest(),
        "source_replies": source_replies,
        "added_replies": added_replies,
        "updates": int(previous.get("updates") or 0) + int(added_replies > 0),
        "first_kept_at": previous.get("first_kept_at") or previous.get("kept_at") or now_iso(),
        "images_ocr": images_ocr,
        "ocr_heading": str((settings.get("output") or {}).get("ocr_heading") or DEFAULT_OCR_HEADING),
        "date": date_str,
    }
    append_jsonl(storage.output_index_path(record.platform), index_entry)
    return dest
