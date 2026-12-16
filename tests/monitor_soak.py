"""Real scheduler / filesystem endurance test. Forum responses are generated locally."""

from __future__ import annotations

import argparse
import json
import os
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch

from backend.core.io_utils import now_iso
from backend.core.models import Post, ThreadRecord, ThreadSummary
from backend.core.settings import SettingsStore
from backend.crawler.engine import CrawlEngine
from backend.platforms.registry import get_adapter
from backend.storage.library import ThreadLibrary
from backend.storage.manager import StorageManager


def test_collection(seconds):
    store = SettingsStore()
    store.update(
        {
            "crawl": {"interval_seconds": 10, "request_delay_seconds": 0, "max_threads_per_cycle": 6},
            "filters": {"min_keyword_hits": 1, "skip_keywords": ["跳过测试"]},
            "nga": {"guest_mode": True, "follow_replies": True, "max_reply_pages": 10},
        }
    )
    engine = CrawlEngine(store)
    adapter = get_adapter("nga", store)
    library = ThreadLibrary(StorageManager(store.storage_root_path()), "nga")
    number = 0

    def listing(limit):
        nonlocal number
        number += 1
        return [
            ThreadSummary("nga", "7", 1, "固定主题", replies=number // 4),
            ThreadSummary("nga", "7", 1000 + number, "新帖 " + str(number)),
            ThreadSummary("nga", "7", 200000 + number, "跳过测试 " + str(number)),
        ]

    def detail(topic):
        posts = [Post(pid=i + 1, lou=i, content="测试专用 " + str(i)) for i in range(topic.replies + 1)]
        return ThreadRecord("nga", "7", topic.tid, topic.subject, crawled_at=now_iso(), posts=posts)

    def log(phase):
        s = engine.snapshot()
        keys = ("cycles", "kept_total", "pruned_total", "updated_total", "added_replies", "failed")
        print(
            json.dumps(
                {
                    "time": now_iso(),
                    "phase": phase,
                    "elapsed": round(monotonic() - start),
                    **{key: s[key] for key in keys},
                    "events": len(s["recent"]),
                    "samples": len(s["timeline"]["points"]),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )

    with (
        patch.object(adapter, "list_threads", side_effect=listing),
        patch.object(adapter, "fetch_thread", side_effect=detail),
    ):
        start = monotonic()
        engine.start("nga")
        last_audit = 0
        try:
            while monotonic() - start < seconds:
                sleep(min(1, seconds))
                s = engine.snapshot()
                assert s["running"] and not s["last_error"], s
                assert len(s["recent"]) <= 40 and len(s["timeline"]["points"]) <= 180
                if s["next_cycle_at"] and s["cycles"] >= last_audit + 1:
                    assert s["kept_total"] == number + 1 and s["pruned_total"] == number, s
                    assert s["added_replies"] == number // 4, s
                    if number == 1 or number % 6 == 0:
                        assert library.search(query="测试专用")["total"] == number + 1
                        log("check")
                    last_audit = number
        finally:
            engine.stop(10)
        assert not engine.running
        log("stopped")
        assert last_audit >= max(1, int(seconds / 12))
        size = library.search()["total"]
        engine.start("nga", once=True)
        deadline = monotonic() + 15
        while engine.running and monotonic() < deadline:
            sleep(0.1)
        assert engine.snapshot()["completed"] and library.search()["total"] == size + 1
        log("restart")
        assert len(list(store.storage_root_path().glob("nga/output/*/*.md"))) == size + 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=3600)
    args = parser.parse_args()
    with TemporaryDirectory() as temp, patch.dict(os.environ, MONITOR_DATA_DIR=temp):
        test_collection(args.seconds)
    print("PASS", flush=True)
