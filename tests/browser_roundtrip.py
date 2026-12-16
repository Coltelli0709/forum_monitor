"""Standalone integration test, all addresses are loopback-only and use ephemeral browser state."""

from tempfile import TemporaryDirectory
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import time, os
from unittest.mock import patch
from backend.core.settings import SettingsStore
from backend.crawler.engine import CrawlEngine
from backend.platforms.registry import get_adapter
from backend.platforms.forum_browser import ForumBrowser


class Server(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if self.path == "/confirm":
            self.send_header("Set-Cookie", "ngaPassportUid=1; Path=/; HttpOnly")
            self.send_header("Set-Cookie", "ngaPassportCid=loopback-only; Path=/; HttpOnly")
            text = "已登录"
        elif self.path == "/":
            text = '<a href="/confirm" title="登录">登录</a>'
        elif "ngaPassportCid=loopback-only" not in self.headers.get("Cookie", ""):
            text = "<title>未登录</title>"
        elif self.path.startswith("/thread.php"):
            text = '<a class="topic" href="/read.php?tid=9">测试主题</a>'
        else:
            text = '<div class="postcontent" id="postcontent0">本地测试正文</div><div id="postcontent1">本地测试回复</div>'
        self.end_headers()
        self.wfile.write(text.encode("utf8"))

    def log_message(self, *args):
        pass


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    Thread(target=server.serve_forever, daemon=True).start()
    local = "http://127.0.0.1:" + str(server.server_port)
    init = ForumBrowser.__init__

    def local_init(self, origin, cookies, *args, **kwargs):
        for row in cookies:
            row["url"] = local + "/"
        init(self, local, cookies, *args, **kwargs)

    with (
        TemporaryDirectory() as d,
        patch.dict(os.environ, MONITOR_DATA_DIR=d),
        patch.object(ForumBrowser, "__init__", local_init),
    ):
        store = SettingsStore()
        store.update(
            {"nga": {"guest_mode": False, "login_url": local + "/"}, "crawl": {"request_delay_seconds": 0}}
        )
        for i in range(2):
            store = SettingsStore()
            engine = CrawlEngine(store)
            adapter = get_adapter("nga", store)
            assert adapter.login_status().logged_in == bool(i)
            engine.start("nga")
            deadline = time.time() + 35
            while time.time() < deadline and engine.running and not engine.snapshot()["cycles"]:
                time.sleep(0.2)
            s = engine.stop()
            assert not s["last_error"] and s["kept_total"] == 1 - i and s["duplicates"] == i, s
            assert "本地测试回复" in next(store.storage_root_path().rglob("*.md")).read_text(encoding="utf8")
        adapter.logout()
        assert not adapter.login_status().logged_in
        print(
            "PASS: isolated local browser sign-in, HttpOnly session, auto-resume, reply, persist, restart, deduplication, logout"
        )
    server.shutdown()


if __name__ == "__main__":
    main()
