"""Read actual captured text only. Never expand a community hit to all replies."""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from backend.core.bbcode import strip_bbcode
from backend.core.io_utils import read_json
from backend.core.models import ThreadRecord
from backend.output.observation_history import indexes, load_run
from backend.research.markdown import recover
from backend.storage.batch import ordered_reads
from backend.storage.library import ThreadLibrary
from backend.storage.manager import StorageManager

FORUMS = {"nga": "NGA", "tieba": "百度贴吧", "xiaohongshu": "小红书", "qzone": "QQ 空间"}
SOURCES = {**FORUMS, "funds": "资金意向", "people": "人员资讯"}
QUOTE = re.compile(r"\[quote(?:=[^\]]*)?\].*?\[/quote\]|<blockquote\b[^>]*>.*?</blockquote>", re.I | re.S)


@dataclass(frozen=True)
class Evidence:
    day: date
    channel: str
    title: str
    text: str
    url: str
    origin: str
    context: str = ""
    ocr: str = ""
    symbol: str = ""


def as_day(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def forum_entries(root: Path, platform, lower, upper, counts, token):
    storage = StorageManager(root)
    library = ThreadLibrary(storage, platform)
    base = storage.platform_root(platform) / "ocr" / "threads"

    def candidates():
        for row in library.entries():
            token.check()
            if row.get("source_kind") == "example" or row["tid"] < 0:
                counts["examples"] += 1
                continue
            saved = as_day(row.get("kept_at"))
            if not saved or saved >= lower:
                yield row, saved

    def load(item):
        row, saved = item
        path = base / (str(row["tid"]) + ".json")
        try:
            output = library.path_for(row)
            if not path.resolve().is_relative_to(root) or not output:
                raise ValueError()
            stored = read_json(path)
            if stored:
                record = ThreadRecord.from_dict(stored)
            else:
                record = recover(output, row, platform)
            if (
                not record
                or record.tid != row["tid"]
                or record.platform != platform
                or not record.posts
                or record.source_kind == "example"
                or record.summary_only
            ):
                raise ValueError()
        except (ValueError, TypeError, OSError, RuntimeError):
            return None, False, saved

        return record, not stored, saved

    for record, recovered, saved in ordered_reads(candidates(), load, token):
        if record is None:
            counts["unavailable"] += 1
            continue
        if recovered:
            counts["markdown"] += 1
        for i, post in enumerate(record.posts):
            day = as_day(post.captured_at) or saved
            if not day or not lower <= day <= upper:
                continue
            main = post.lou == 0 or (post.lou < 0 and i == 0)
            text = strip_bbcode(QUOTE.sub(" ", post.content))
            ocr = "\n".join(image.ocr_text for image in post.images if image.ocr_text)
            if main:
                text = record.subject + "\n" + text
            origin = "主帖" if main else (str(post.lou) + " 楼" if post.lou > 0 else "回复")
            if text or ocr:
                counts["floors"] += 1
                if not post.captured_at:
                    counts["legacy"] += 1
                yield Evidence(day, platform, record.subject, text, record.url, origin, ocr=ocr)


def observation_entries(root, mode, lower, upper, counts, token):
    folder = root / "observations" / mode
    seen = set()
    # One appearance for a URL within an observation mode, at the first recorded run.
    for index in sorted(indexes(folder), key=lambda r: r.get("completed_at", "")):
        token.check()
        day = as_day(index.get("completed_at"))
        if not day or day > upper:
            continue
        if day < lower:
            seen.update(row.get("url") for row in index["items"])
            continue
        result = load_run(folder, index["id"])
        if not result or result.get("notice"):
            counts["unavailable"] += 1
            continue
        for item in result["items"]:
            if not item.get("url") or item["url"] in seen:
                continue
            seen.add(item["url"])
            context = item["source"] if mode == "funds" else item.get("company", "")
            counts["articles"] += 1
            yield Evidence(
                day,
                mode,
                item["title"],
                item["title"] + "\n" + item["content"],
                item["url"],
                item["source"],
                context,
                symbol=item.get("symbol", ""),
            )


def scan(root, channels, lower, upper, token, counts: Counter):
    for channel in channels:
        token.check()
        generator = forum_entries if channel in FORUMS else observation_entries
        yield from generator(root, channel, lower, upper, counts, token)
