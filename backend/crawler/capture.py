"""Process new floors only and keep every previously exported floor intact."""

from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

from backend.core.bbcode import strip_bbcode
from backend.core.io_utils import now_iso, write_json
from backend.crawler.updates import new_replies, previous_record
from backend.ocr.stage import enrich_record_with_ocr
from backend.output.exporter import export_thread

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}


def download_images(adapter, record, storage, limit, token):
    """Cache by URL so a shifted floor or changed image order cannot reuse unrelated pixels."""
    if limit <= 0:
        return
    folder = None
    for post in record.posts:
        for image in post.images:
            token.check()
            if limit <= 0:
                return
            url = image.url.strip()
            if not url:
                continue
            if folder is None:
                folder = storage.raw_image_dir(record.platform, record.tid)
            suffix = Path(urlsplit(url).path).suffix.lower()
            if suffix not in IMAGE_SUFFIXES:
                suffix = ".jpg"
            dest = folder / (sha256(url.encode()).hexdigest()[:24] + suffix)
            if not dest.is_file() or not dest.stat().st_size:
                temporary = dest.with_suffix(".part")
                try:
                    if (
                        not adapter.fetch_image(url, temporary)
                        or not temporary.is_file()
                        or not temporary.stat().st_size
                    ):
                        continue
                    temporary.replace(dest)
                finally:
                    temporary.unlink(missing_ok=True)
            image.local_path = str(dest)
            limit -= 1


def save_capture(adapter, item, record, storage, settings, token, progress) -> int:
    """Return the number of added replies. An unchanged refresh leaves all outputs untouched."""
    options = settings.get(record.platform, {})
    ocr = settings.get("ocr", {})
    remaining = int(ocr.get("max_images_per_thread", 100))
    added = 0
    pending = record
    if item.previous:
        old = previous_record(storage, item)
        for post in old.posts:
            # Older v2 files only recorded a timestamp for the whole thread.
            if not post.captured_at:
                post.captured_at = item.previous.get("kept_at") or old.crawled_at
        replies = new_replies(old, record)
        record = replace(old, crawled_at=record.crawled_at, posts=old.posts + replies)
        record.posts.sort(key=lambda post: post.lou)
        added = len(record.posts) - item.previous["posts"]
        if not added:
            return 0
        # Only new images enter download/OCR. Never process paths from an imported JSON file.
        pending = replace(record, posts=replies)
        remaining -= sum(bool(img.local_path) for post in old.posts for img in post.images)

    if remaining > 0 and options.get("download_images", True) and any(p.images for p in pending.posts):
        progress(f"下载图片 · {record.tid}")
        download_images(adapter, pending, storage, remaining, token)

    token.check()
    stamp = now_iso()
    for post in pending.posts:
        post.captured_at = stamp
    raw = record.to_dict()
    for post in raw["posts"]:
        for image in post["images"]:
            image["ocr_text"] = ""
    write_json(storage.raw_thread_path(record.platform, record.tid), raw)
    for post in raw["posts"]:
        post["content"] = strip_bbcode(post["content"])
    write_json(
        storage.cleaned_thread_path(record.platform, record.tid),
        {"thread": raw, "filter": {"keyword": ""}, "cleaned_at": now_iso()},
    )
    if ocr.get("enabled", True) and any(i.local_path for p in pending.posts for i in p.images):
        progress(f"识别图片文字 · {record.tid}")
        enrich_record_with_ocr(pending, storage, settings, token)
    token.check()
    write_json(storage.ocr_thread_path(record.platform, record.tid), record.to_dict())
    export_thread(
        record,
        storage,
        settings,
        previous=item.previous,
        source_replies=item.summary.replies,
        added_replies=added,
    )
    return added
