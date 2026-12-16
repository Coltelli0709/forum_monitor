"""Pick new topics and reply updates within one scan's request budget."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from backend.core.io_utils import read_json
from backend.core.models import Post, ThreadRecord, ThreadSummary
from backend.output.exporter import CAPTURE_VERSION
from backend.storage.library import ThreadLibrary


@dataclass
class WorkItem:
    summary: ThreadSummary
    previous: dict | None = None


def reply_checkpoint(summary: ThreadSummary, options: dict) -> dict:
    return {
        "source_replies": summary.replies,
        "pages": options.get("max_reply_pages", 1),
        "posts": options.get("max_posts_per_thread", 200),
    }


def should_update(summary: ThreadSummary, options: dict, state: dict, exported: dict) -> bool:
    if not options.get("follow_replies") or summary.tid <= 0:
        return False
    if summary.platform not in ("nga", "tieba"):
        return False
    previous = max(0, int(exported.get("posts", 0)) - 1)
    saved = state.get("reply_checkpoint") or {}
    checkpoint = reply_checkpoint(summary, options)
    last_replies = saved.get("source_replies", exported.get("source_replies", previous))
    if summary.replies <= previous:
        return False
    # A very long thread may already have filled the page/volume budget.
    # Don't repeat an identical scan until its count or the budget changes.
    increased = any(checkpoint[key] > saved.get(key, checkpoint[key]) for key in ("pages", "posts"))
    return summary.replies > last_replies or increased


def plan_scan(
    summaries: Iterable[ThreadSummary],
    library: ThreadLibrary,
    seen: dict,
    options: dict,
    rules: dict | None,
    limit: int,
    cycle: int,
) -> tuple[list[WorkItem], int]:
    index = {row["tid"]: row for row in library.entries()}
    fresh, updates, retries = [], [], []
    duplicates = 0
    for summary in summaries:
        key = str(summary.tid)
        state = seen.get(key) if isinstance(seen.get(key), dict) else {}
        if rules is not None and state.get("status") == "skipped" and state.get("rules") == rules:
            duplicates += 1
            continue
        row = index.get(summary.tid)
        saved = row and row.get("capture_version") == CAPTURE_VERSION and library.path_for(row)
        if saved and not should_update(summary, options, state, row):
            duplicates += 1
            continue
        item = WorkItem(summary, row if saved else None)
        if state.get("error"):
            retries.append(item)
        elif saved:
            updates.append(item)
        else:
            fresh.append(item)

    # Avoid a busy thread or one failing page monopolising every small scan.
    if fresh and updates:
        reserved = max(1, limit // 3) if limit > 1 else cycle % 2
        split = min(len(fresh), limit - reserved)
        order = fresh[:split] + updates + fresh[split:]
    else:
        order = fresh + updates
    return (order + retries)[:limit], duplicates


def previous_record(storage, item: WorkItem) -> ThreadRecord:
    summary = item.summary
    path = storage.ocr_thread_path(summary.platform, summary.tid)
    record = ThreadRecord.from_dict(read_json(path, default={}))
    if (
        record.platform != summary.platform
        or record.tid != summary.tid
        or not record.posts
        or len(record.posts) < int(item.previous.get("posts", 0))
    ):
        raise ValueError("缺少完整的历史楼层，已保留原 Markdown。请检查 ocr/threads 文件夹")
    return record


def new_replies(previous: ThreadRecord, current: ThreadRecord) -> list[Post]:
    """Platform post IDs are stable across paging. Fall back to floor for older data."""
    ids = {post.pid for post in previous.posts if post.pid}
    floors = {post.lou for post in previous.posts}
    anonymous = {post.lou for post in previous.posts if not post.pid}
    result = []
    for post in current.posts:
        if post.lou == 0:
            continue
        if post.pid and (post.pid in ids or post.lou in anonymous):
            continue
        if not post.pid and post.lou in floors:
            continue
        result.append(post)
        floors.add(post.lou)
        if post.pid:
            ids.add(post.pid)
        else:
            anonymous.add(post.lou)
    return result
