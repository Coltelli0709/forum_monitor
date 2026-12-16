"""Offline coverage of the login → search → persist path."""

import os
from tempfile import TemporaryDirectory
from threading import Event
from time import time
from unittest import TestCase
from unittest.mock import patch

from backend.core.settings import SettingsStore
from backend.crawler.engine import CrawlEngine
from backend.platforms.base import LoginStatus, PlatformLoginRequired
from backend.platforms.nga.parser import parse_thread_html
from backend.platforms.registry import get_adapter
from backend.platforms.sessions import valid_rows
from backend.platforms.social import load_social, social_url
from backend.observations.web import Page


class WorkflowTests(TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        with patch.dict(os.environ, MONITOR_DATA_DIR=root.name):
            self.settings = SettingsStore()
        self.settings.update(
            {
                "nga": {"fid": 7, "guest_mode": False, "title_keyword": "目标"},
                "crawl": {"request_delay_seconds": 0},
            }
        )
        self.engine = CrawlEngine(self.settings)
        self.adapter = get_adapter("nga", self.settings)

    def test_login_then_read_only_matching_topics_with_one_renewal(self):
        logged_out = LoginStatus("nga")
        pending = LoginStatus("nga", state="pending")
        ok = LoginStatus("nga", state="success", logged_in=True)
        board = '<a class="topic" href="/read.php?tid=123">目标 A</a><a class="topic" href="/read.php?tid=456">其他</a>'
        thread = '<p id="postcontent0">正文</p><p id="postcontent1">回复</p>'
        with (
            patch.object(self.adapter, "login_status", side_effect=[logged_out, ok, ok, ok]),
            patch.object(self.adapter, "start_login", return_value=pending) as start,
            patch.object(
                self.adapter._login,
                "saved_cookies",
                return_value={"ngaPassportUid": "1", "ngaPassportCid": "test"},
            ),
            patch(
                "backend.platforms.forum_browser.ForumBrowser.read",
                side_effect=[PlatformLoginRequired("过期"), board, thread],
            ) as read,
        ):
            self.assertTrue(self.engine._run_cycle())
            self.assertEqual(start.call_count, 2)
            self.assertEqual(read.call_count, 3)
            self.assertIn("tid=123", read.call_args.args[0])
        snapshot = self.engine.snapshot()
        self.assertEqual((snapshot["discovered"], snapshot["matched"], snapshot["kept_total"]), (2, 1, 1))
        files = list(self.settings.storage_root_path().rglob("*.md"))
        self.assertEqual(len(files), 1)
        self.assertIn("回复", files[0].read_text(encoding="utf8"))

    def test_cancel_during_login_never_starts_browser_scan(self):
        opened = Event()

        def login():
            opened.set()
            return LoginStatus("nga", state="pending")

        with (
            patch.object(self.adapter, "start_login", side_effect=login),
            patch.object(self.adapter, "cancel_login") as cancel,
            patch.object(self.adapter, "scan") as scan,
        ):
            self.engine.start("nga")
            self.assertTrue(opened.wait(3))
            self.assertFalse(self.engine.stop(3)["running"])
            cancel.assert_called_once()
            scan.assert_not_called()
            self.assertFalse(self.engine.snapshot()["last_error"])

    def test_visitor_and_expired_cookies_do_not_mark_logged_in(self):
        cookie = {"name": "SUB", "value": "visitor", "domain": ".weibo.com"}
        self.assertFalse(valid_rows([cookie], "weibo"))
        self.assertFalse(
            valid_rows([dict(cookie, name="BDUSS", domain=".baidu.com", expires=time() - 120)], "tieba")
        )
        self.assertFalse(valid_rows([dict(cookie, name="web_session")], "rednote"))
        for platform in ("tieba", "xiaohongshu", "qzone"):
            adapter = get_adapter(platform, self.settings)
            self.assertTrue(adapter.requires_login(self.settings.load()))
            self.assertFalse(adapter.requires_login({platform: {"guest_mode": True}}))

    def test_logged_in_reads_rendered_page_before_guest_http(self):
        url = social_url(
            "https://www.xiaohongshu.com/search_result/abcdef1234567890?xsec_token=example",
            "rednote",
            "entry",
        )
        self.assertIn("/explore/", url)
        with (
            patch("backend.platforms.social.fetch") as http,
            patch("backend.platforms.social.render_page", return_value=Page(url, b"ok")) as render,
        ):
            self.assertEqual(load_social(url, "article", lambda page: True, cookies=[{}]).content, b"ok")
            render.assert_called_once()
            http.assert_not_called()

    def test_nga_rendered_wrapper_is_not_a_duplicate_reply(self):
        html = """<tr class="postrow"><td><a id="postauthor0">作者</a>
        <a name="l20" href="/read.php?tid=123&amp;page=2#pid987Anchor">#20</a>
        <span id="postcontentandsubject0"><span id="postdate0">2026-12-11 16:08</span>
        <p class="postcontent" id="postcontent0">一条回复<img src="about:blank"></p></span></td></tr>"""
        _, posts = parse_thread_html(html, 123)
        self.assertEqual(len(posts), 1)
        self.assertEqual((posts[0]["author"], posts[0]["lou"], posts[0]["pid"]), ("作者", 20, 987))
        self.assertEqual(posts[0]["content"], "一条回复")
