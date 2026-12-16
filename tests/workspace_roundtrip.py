"""Exercise the actual UI against local fixtures. No live platform or real settings required."""

import os
import socket
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

import uvicorn
from playwright.sync_api import expect, sync_playwright

from backend.cleaning.archive import PrunedArchive
from backend.core.io_utils import write_json
from backend.core.models import ImageRef, Post, ThreadRecord
from backend.output.exporter import export_thread
from backend.output.observations import persist_observation
from backend.platforms.browser import launch
from backend.storage.manager import StorageManager


def seed_workspace(data):
    store = StorageManager(data / "storage")
    write_json(
        data / "config/settings.json",
        {"crawl": {"request_delay_seconds": 0}, "nga": {"fid": 7, "guest_mode": True}},
    )
    for tid in range(200, 257):
        posts = [Post(pid=0, lou=0, author="测试用户", content="普通内容")]
        if tid == 203:
            posts.append(
                Post(
                    pid=10,
                    lou=1,
                    author="样本",
                    content="单位测试 [1].* 图像文字",
                    images=[ImageRef(ocr_text="图片测试 [1].* 关键信息")],
                )
            )
        export_thread(
            ThreadRecord(
                "nga",
                "7",
                tid,
                "话题存档 " + str(tid),
                author="测试用户",
                url="https://bbs.nga.cn/read.php?tid=" + str(tid),
                posts=posts,
            ),
            store,
            added_replies=1 if tid == 203 else 0,
        )

    archive = PrunedArchive(data / "storage")
    for tid in range(31):
        archive.save(
            "topics",
            "nga",
            "过滤记录 " + str(tid),
            "https://example.org/" + str(tid),
            key=str(tid),
            reason="关键词",
            stage="规则",
            captured={"content": "检索词组_" + str(tid) + "_测试"},
        )
    for mode in ("people", "funds"):
        params = (
            {
                "industry": "银行",
                "company": "工商银行",
                "name": "示例",
                "leader_url": "",
                "platforms": ["official"],
                "prune_namesakes": False,
            }
            if mode == "people"
            else {"organizations": ["icbc"], "signals_only": True}
        )
        for run in (1, 2):
            persist_observation(
                data / "storage" / "observations" / mode,
                mode,
                {
                    "query": {**params, "start": "2026-11-01", "end": "2026-11-15"},
                    "id": f"{run:012x}",
                    "completed_at": f"2026-11-{run + 15}T12:00:00",
                    "pruned_count": 0,
                    "sources": [
                        {"name": "工商银行", "status": "ok", "count": run + 1, "message": "公开内容"}
                    ],
                    "items": [
                        {
                            "source": "工商银行",
                            "title": "测试公告 " + str(i),
                            "published": "2026-11-10",
                            "content": "测试正文" + str(run if i == 1 else i),
                            "url": "https://example.org/" + str(i),
                        }
                        for i in range(run + 1)
                    ],
                    "people": [],
                },
            )


def navigate(page, label):
    page.locator("#mode-nav").get_by_role("link", name=label, exact=True).click()
    expect(page.locator("h1")).to_have_text(label)


def check_workspace(page, base):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def get(q):
        return page.locator("#" + q)

    expect(get("data-count")).to_have_text("57 条")
    get("input-nga-follow").check()
    get("btn-save-source").click()
    expect(get("source-message")).to_have_text("来源已保存")
    assert page.request.get(base + "/api/settings").json()["settings"]["nga"]["follow_replies"]
    get("jump-to-data").click()
    expect(get("thread-query")).to_be_focused()
    expect(page.locator(".thread-item")).to_have_count(25)
    get("thread-next").click()
    expect(get("thread-position")).to_have_text("26–50 / 57")
    get("thread-next").click()
    expect(get("thread-position")).to_have_text("51–57 / 57")
    expect(page.locator(".thread-item")).to_have_count(7)
    get("thread-prev").click()
    expect(get("thread-position")).to_have_text("26–50 / 57")
    for value in ["ocr", "replies", "updated"]:
        get("thread-kind").select_option(value)
        expect(get("data-count")).to_have_text("1 条")
        expect(page.locator(".thread-item").first).to_contain_text("话题存档 203")
    get("thread-query").fill("[1].*")
    get("thread-query").press("Enter")
    expect(page.locator(".thread-snippet")).to_contain_text("图像文字")
    page.locator(".thread-item").first.click()
    expect(get("thread-preview")).to_contain_text("关键信息")
    expect(get("reader-position")).to_have_text("命中 1 / 2")
    get("match-next").click()
    expect(get("reader-position")).to_have_text("命中 2 / 2")
    expect(get("thread-link").locator("a")).to_have_attribute("href", "https://bbs.nga.cn/read.php?tid=203")
    get("thread-since").fill("2027-01-02")
    get("thread-until").fill("2026-01-01")
    page.locator("#thread-filters button[type=submit]").click()
    expect(get("thread-feedback")).to_contain_text("不能晚于")
    get("thread-today").click()
    expect(get("thread-feedback")).to_have_text("")
    page.locator("#thread-filters button[type=reset]").click()
    expect(get("data-count")).to_have_text("57 条")
    expect(get("thread-reader")).to_be_hidden()
    page.get_by_role("button", name="百度贴吧", exact=True).click()
    get("input-tieba-source_mode").select_option("example")
    get("btn-crawl-once").click()
    expect(get("crawl-progress")).to_have_text("本轮采集完成", timeout=9000)
    expect(get("data-count")).to_have_text("3 条")
    assert not page.request.get(base + "/api/crawl/status").json()["crawl"]["running"]
    get("crawl-history").locator("summary").click()
    expect(page.locator("#crawl-events button")).to_have_count(3)
    page.locator("#crawl-events button").first.click()
    expect(get("thread-preview")).to_contain_text("本地示例")
    get("btn-crawl-start").click()
    expect(get("btn-scan-now")).to_be_visible(timeout=10000)
    get("btn-scan-now").click()
    page.wait_for_function(
        "async () => (await (await fetch('/api/crawl/status')).json()).crawl.cycles >= 2", timeout=12000
    )
    get("btn-crawl-stop").click()
    expect(get("btn-crawl-start")).to_be_enabled(timeout=5000)
    page.get_by_role("button", name="NGA", exact=True).click()
    expect(get("input-nga-follow")).to_be_checked()
    for mode, label in (("people", "人员观察"), ("funds", "大型集体资金意向观察")):
        navigate(page, label)
        panel = get(mode + "-page")
        select = panel.locator("[data-history]")
        expect(select.locator("option")).to_have_count(2)
        expect(panel.locator(".observation-compare")).to_contain_text("多出 1 条，正文变化 1 条")
        panel.get_by_label("只看差异").check()
        expect(panel.locator(".observation-list article:visible")).to_have_count(2)
        select.select_option(index=1)
        expect(panel.locator(".observation-compare")).to_have_count(0)
        expect(panel.locator(".observation-list")).to_contain_text("测试正文1")
        panel.locator("[data-restore-query]").click()
        expect(panel.locator("input[name=start]")).to_have_value("2026-11-01")
        if mode == "people":
            expect(panel.locator("input[name=company]")).to_have_value("工商银行")
            expect(panel.locator("input[name=platform]:checked")).to_have_count(1)
            expect(panel.locator("input[name=prune_namesakes]")).not_to_be_checked()
        else:
            expect(panel.get_by_label("工商银行")).to_be_checked()
            expect(panel.locator("input[name=signals_only]")).to_be_checked()
    print("PASS history, compare and reuse in both observation modes")
    navigate(page, "剪枝记录")
    pruned = get("pruned-page")
    expect(pruned.locator("article")).to_have_count(25)
    pruned.locator("[data-forward]").click()
    expect(pruned.locator("article")).to_have_count(6)
    pruned.get_by_label("搜索剪枝内容").fill("词组_9_")
    pruned.get_by_role("button", name="查询").click()
    expect(pruned.locator("article")).to_have_count(1)
    pruned.get_by_role("button", name="下次保留").click()
    expect(pruned.get_by_role("button", name="取消保留")).to_be_visible()
    pruned.get_by_label("只看已标记保留").check()
    expect(pruned.locator("[data-count]")).to_have_text("1–1 / 1")
    navigate(page, "研究看板")
    research = get("research-page")
    research.locator("[name=name]").fill("测试产品")
    research.locator("[name=symbol]").fill("002594.SZ")
    research.locator("[name=aliases]").fill("关键信息")
    research.locator("[data-add]").click()
    research.locator("[data-run]").click()
    expect(research.locator(".evidence").first).to_contain_text("图片命中")
    research.locator("[data-export]").click()
    expect(research.locator("[data-copy]")).to_be_visible()
    navigate(page, "大型集体资金意向观察")
    get("funds-page").locator("[data-use-watch]").click()
    expect(get("funds-page").locator("[name=filings]")).to_have_value("002594.SZ")
    print("PASS review, keep, OCR analysis, exports and filing selection")
    navigate(page, "监视模式")
    for folder, count in [("测试 目录", "0 条"), ("storage", "57 条")]:
        get("input-storage-root").fill(folder)
        get("input-storage-root").press("Enter")
        expect(get("storage-msg")).to_have_text("路径已保存")
        expect(get("data-count")).to_have_text(count)
        for mode in ("funds", "people"):
            expect(get(mode + "-page").locator("[data-history] option")).to_have_count(
                2 if folder == "storage" else 1
            )
    page.reload()
    expect(get("input-storage-root")).to_have_value("storage")
    expect(get("data-count")).to_have_text("57 条")
    print("PASS changing storage roots refreshes topics and observations")
    assert not errors, errors
    print(
        "PASS full text search, pagination, date validation, result preview, manual scan, history, single round and stop"
    )


def main(check=check_workspace):
    with (
        TemporaryDirectory() as temp,
        patch.dict(os.environ, MONITOR_DATA_DIR=temp),
        socket.socket() as listener,
    ):
        from backend.api.server import create_app

        seed_workspace(Path(temp))
        app = create_app()
        listener.bind(("127.0.0.1", 0))
        base = "http://127.0.0.1:" + str(listener.getsockname()[1])
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            until = time.monotonic() + 10
            while not server.started and worker.is_alive() and time.monotonic() < until:
                time.sleep(0.05)
            assert server.started, "Local verification server did not start"
            with sync_playwright() as pw:
                browser = launch(pw, headless=True)
                page = browser.new_page(viewport={"width": 1260, "height": 860})
                page.goto(base)
                check(page, base)
                browser.close()
        finally:
            app.state.engine.stop(wait_seconds=5)
            server.should_exit = True
            worker.join(10)


if __name__ == "__main__":
    main()
