"""Reply refresh, archive search and one-shot collection regressions."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import patch

from bs4 import BeautifulSoup

from backend.cleaning.exceptions import KeepList
from backend.cleaning.archive import PrunedArchive
from backend.core.io_utils import append_jsonl
from backend.core.models import ImageRef, Post, ThreadRecord, ThreadSummary
from backend.core.settings import SettingsStore
from backend.crawler.engine import CrawlEngine
from backend.crawler.updates import new_replies
from backend.output.exporter import export_thread
from backend.platforms.nga.parser import parse_thread_list_html
from backend.platforms.registry import get_adapter
from backend.platforms.tieba.parser import thread_links
from backend.storage.library import ThreadLibrary
from backend.storage.manager import StorageManager


def topic(tid=100, replies=1):
    return ThreadSummary(
        "nga", "7", tid, f"帖子 {tid}", replies=replies, url=f"https://bbs.nga.cn/read.php?tid={tid}"
    )


def record(summary, count=2):
    return ThreadRecord(
        "nga",
        summary.fid,
        summary.tid,
        summary.subject,
        author="楼主",
        url=summary.url,
        crawled_at="2026-12-16T11:00:00",
        posts=[Post(pid=n * 10, lou=n, author=f"作者{n}", content=f"楼层文字{n}") for n in range(count)],
    )


class MonitoringTests(TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        with patch.dict(os.environ, MONITOR_DATA_DIR=root.name):
            self.store = SettingsStore()
        self.store.update(
            {
                "nga": {"guest_mode": True, "follow_replies": True, "max_reply_pages": 1},
                "crawl": {"request_delay_seconds": 0, "max_threads_per_cycle": 2},
            }
        )
        self.storage = StorageManager(self.store.storage_root_path())
        self.library = ThreadLibrary(self.storage, "nga")
        self.engine = CrawlEngine(self.store)
        self.addCleanup(self.engine.stop)
        self.adapter = get_adapter("nga", self.store)

    def scan(self, summary, body):
        with (
            patch.object(self.adapter, "list_threads", return_value=[summary]),
            patch.object(self.adapter, "fetch_thread", return_value=body) as fetch,
        ):
            self.assertTrue(self.engine._run_cycle())
            return fetch.call_count

    def test_list_extracts_reply_counts_from_correct_topic(self):
        html = '<table><tr><td class="replies">1,021</td><td><a class="topic" href="/read.php?tid=3">主题</a></td></tr></table>'
        self.assertEqual(parse_thread_list_html(html)[0]["replies"], 1021)
        page = BeautifulSoup(
            '<li class="j_thread_list"><span class="threadlist_rep_num">74</span><a href="/p/8">帖子</a></li>',
            "html.parser",
        )
        self.assertEqual(thread_links(page, "摄影")[0].replies, 74)

    def test_tieba_follow_reads_paginated_replies_without_rewriting_duplicates(self):
        self.store.update(
            {
                "platforms": {"enabled": ["tieba"]},
                "tieba": {"guest_mode": True, "follow_replies": True, "max_reply_pages": 2},
            }
        )
        listed = 1

        def page(route, selector):
            if route.startswith("/f?"):
                return (
                    f'<li><span class="threadlist_rep_num">{listed}</span><a href="/p/88">作品讨论</a></li>'
                )
            if route == "/p/88?pn=2":
                return '<div class="d_post_content">第二页的新回复</div>'
            self.assertEqual(route, "/p/88?pn=1")
            pager = '<div class="l_pager"><a href="/p/88?pn=2">下一页</a></div>' if listed > 1 else ""
            return '<div class="d_post_content">正文</div><div class="d_post_content">旧回复</div>' + pager

        with patch("backend.platforms.tieba.adapter.ForumBrowser.read", side_effect=page) as read:
            self.assertTrue(self.engine._run_cycle())
            listed = 2
            self.assertTrue(self.engine._run_cycle())
            self.assertTrue(self.engine._run_cycle())
            self.assertEqual(read.call_count, 6)
        path, entry = ThreadLibrary(self.storage, "tieba").detail(88)
        self.assertEqual(entry["added_replies"], 1)
        text = path.read_text(encoding="utf-8")
        self.assertIn("第二页的新回复", text)
        self.assertEqual(text.count("旧回复"), 1)

    def test_follow_reply_preserves_history_and_ocr_without_inflating_trend(self):
        initial = record(topic())
        initial.posts[0].images = [ImageRef("https://img.nga.cn/attachments/x.jpg", ocr_text="存档文字")]
        self.store.update({"nga": {"download_images": False}})
        self.scan(topic(), initial)
        original, _ = self.library.detail(100)
        self.assertEqual(self.scan(topic(), None), 0)
        updated = record(topic(), 4)
        updated.posts[0].content = "重复抓取时已变化的正文"
        del updated.posts[1]
        self.assertEqual(self.scan(topic(replies=3), updated), 1)
        path, info = self.library.detail(100)
        self.assertEqual(path, original)
        self.assertEqual(info["posts"], 4)
        self.assertEqual(info["updates"], 1)
        self.assertEqual(info["added_replies"], 2)
        content = path.read_text(encoding="utf-8")
        self.assertIn("存档文字", content)
        self.assertNotIn("重复抓取", content)
        for n in range(4):
            self.assertEqual(content.count(f"楼层文字{n}"), 1)
        self.assertEqual(self.scan(topic(replies=3), None), 0)
        status = self.engine.snapshot()
        self.assertEqual((status["kept_total"], status["updated_total"], status["added_replies"]), (1, 1, 2))
        self.assertEqual(len(list(self.storage.root.rglob("*.md"))), 1)
        self.assertEqual(self.library.search(kind="updated")["total"], 1)

    def test_expanding_page_limit_checks_once_even_without_new_count(self):
        self.scan(topic(replies=30), record(topic(), 20))
        self.assertEqual(self.scan(topic(replies=30), None), 0)
        self.store.update({"nga": {"max_reply_pages": 2}})
        self.assertEqual(self.scan(topic(replies=30), record(topic(), 31)), 1)
        self.assertEqual(self.engine.snapshot()["added_replies"], 11)
        self.assertEqual(self.scan(topic(replies=30), None), 0)

    def test_follow_off_and_no_new_visible_floors(self):
        self.store.update({"nga": {"follow_replies": False}})
        self.scan(topic(), record(topic()))
        self.assertEqual(self.scan(topic(replies=2), None), 0)
        self.store.update({"nga": {"follow_replies": True}})
        self.assertEqual(self.scan(topic(replies=2), record(topic())), 1)
        self.assertEqual(self.scan(topic(replies=2), None), 0)
        self.assertEqual(self.engine.snapshot()["updated_total"], 0)

    def test_post_id_and_floor_deduplication(self):
        old = record(topic())
        new = record(topic())
        new.posts = [Post(pid=10, lou=2), Post(lou=0), Post(pid=40, lou=3), Post(pid=40, lou=3)]
        self.assertEqual([p.pid for p in new_replies(old, new)], [40])

    def test_edits_are_preserved_when_following(self):
        self.scan(topic(), record(topic()))
        original, _ = self.library.detail(100)
        original.write_text("个人笔记", encoding="utf-8")
        self.scan(topic(replies=2), record(topic(), 3))
        current, _ = self.library.detail(100)
        self.assertNotEqual(original, current)
        self.assertEqual(original.read_text(encoding="utf-8"), "个人笔记")
        self.assertIn("楼层文字2", current.read_text(encoding="utf-8"))
        self.assertEqual(self.library.search()["total"], 1)

    def test_broken_history_never_replaces_markdown(self):
        self.scan(topic(), record(topic()))
        original, _ = self.library.detail(100)
        content = original.read_bytes()
        self.storage.ocr_thread_path("nga", 100).write_text("{}", encoding="utf-8")
        self.scan(topic(replies=2), record(topic(), 3))
        self.assertEqual(self.engine.snapshot()["failed"], 1)
        self.assertEqual(original.read_bytes(), content)

    def test_failed_topic_does_not_starve_next_topic(self):
        self.store.update({"crawl": {"max_threads_per_cycle": 1}})
        with (
            patch.object(self.adapter, "list_threads", return_value=[topic(10), topic(11)]),
            patch.object(
                self.adapter, "fetch_thread", side_effect=[ValueError("暂时失败"), record(topic(11))]
            ) as fetch,
        ):
            self.engine._run_cycle()
            self.engine._run_cycle()
        self.assertEqual([call.args[0].tid for call in fetch.call_args_list], [10, 11])
        self.assertEqual(self.library.search()["total"], 1)

    def test_single_round_and_wake_without_parallel_worker(self):
        def wait_for(condition):
            deadline = monotonic() + 4
            while not condition() and monotonic() < deadline:
                sleep(0.02)
            self.assertTrue(condition(), self.engine.snapshot())

        with (
            patch.object(self.adapter, "list_threads", return_value=[topic()]),
            patch.object(self.adapter, "fetch_thread", return_value=record(topic())) as fetch,
        ):
            self.engine.start("nga", once=True)
            wait_for(lambda: not self.engine.running)
            self.assertEqual(self.engine.snapshot()["cycles"], 1)
            self.assertFalse(self.engine.scan_now())
            self.engine.start("nga")
            wait_for(lambda: self.engine.snapshot()["next_cycle_at"])
            self.assertTrue(self.engine.scan_now())
            wait_for(lambda: self.engine.snapshot()["cycles"] > 1)
            self.engine.stop()
            fetch.assert_called_once()

    def test_fulltext_and_pagination_work_after_storage_move(self):
        for i in range(56):
            body = record(topic(i + 1), 1)
            if i == 2:
                body.posts.append(
                    Post(pid=100, lou=1, content="检索内容", images=[ImageRef(ocr_text="Pixel 42")])
                )
            export_thread(body, self.storage)
        self.assertEqual(self.library.search(offset=50)["total"], 56)
        self.assertEqual(len(self.library.search(offset=50)["threads"]), 6)
        self.assertEqual(self.library.search(kind="ocr")["total"], 1)
        self.assertEqual(self.library.search(kind="replies")["total"], 1)
        self.assertEqual(self.library.search(query="检索内容")["total"], 1)
        self.assertEqual(self.library.search(until="1999-01-01")["total"], 0)
        target = self.storage.root.parent / "新地址"
        self.storage.root.rename(target)
        migrated = ThreadLibrary(StorageManager(target), "nga")
        hit = migrated.search(query="pixel 42")["threads"][0]
        self.assertEqual(hit["tid"], 3)
        self.assertIn("Pixel 42", hit["snippet"])
        self.assertTrue(Path(hit["output_path"]).is_relative_to(target))
        self.assertTrue(migrated.detail(3)[0].is_file())

    def test_mark_pruned_post_and_reconsider_only_that_post(self):
        self.store.update({"filters": {"min_keyword_hits": 1, "skip_keywords": ["帖子", "楼层文字"]}})
        self.assertEqual(self.scan(topic(), None), 0)
        archive = PrunedArchive(self.storage.root)
        rows, total = archive.list("topics", query="帖子")
        self.assertEqual(total, 1)
        key = rows[0]["key"]
        keep = KeepList(self.storage.root)
        keep.set("nga", key, True)
        self.assertEqual(archive.list("topics", only_keep=True)[1], 1)
        self.assertEqual(self.scan(topic(101), None), 0)
        self.assertEqual(self.scan(topic(), record(topic())), 1)
        self.assertEqual(self.library.search()["total"], 1)
        keep.set("nga", key, False)
        self.assertEqual(archive.list("topics", only_keep=True)[1], 0)
        self.assertEqual(archive.list("topics", limit=1, offset=1)[1], 2)
        with self.assertRaises(ValueError):
            keep.set("nga", "../path", True)

    def test_legacy_capture_date_is_preserved_when_updating(self):
        self.scan(topic(), record(topic()))
        from backend.core.io_utils import read_json, write_json

        path = self.storage.ocr_thread_path("nga", 100)
        row = read_json(path)
        row["posts"][0]["captured_at"] = "2023-01-01T01:01:01"
        row["posts"][1].pop("captured_at", None)
        write_json(path, row)
        self.scan(topic(replies=2), record(topic(), 3))
        stamps = [post["captured_at"] for post in read_json(path)["posts"]]
        self.assertEqual(stamps[0], "2023-01-01T01:01:01")
        self.assertTrue(all(stamps))

    def test_large_search_order_and_missing_counts(self):
        for i in range(1, 105):
            export_thread(record(topic(i)), self.storage)
        missing, _ = self.library.detail(60)
        missing.rename(missing.with_suffix(".saved"))
        found = self.library.search(query="楼层文字1", offset=43, limit=5)
        self.assertEqual(found["total"], 103)
        self.assertEqual(found["unreadable"], 1)
        self.assertEqual([r["tid"] for r in found["threads"]], [61, 59, 58, 57, 56])
        self.assertEqual(self.library.search(query="未出现的短语")["unreadable"], 1)

    def test_index_cannot_read_files_from_another_collection(self):
        path = Path(self.store.root) / "other" / "2026-12-16" / "19_secret.md"
        path.parent.mkdir(parents=True)
        path.write_text("private", encoding="utf-8")
        append_jsonl(self.storage.output_index_path("nga"), {"tid": 19, "output_path": str(path)})
        self.assertEqual(self.library.detail(19), (None, {}))
        self.assertEqual(self.library.search(query="private")["total"], 0)
        self.assertTrue(self.library.search()["threads"][0]["missing"])
