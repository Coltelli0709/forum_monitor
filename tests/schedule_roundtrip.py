"""Check the real timers and UI offline. Use --periods 2 for 30 minutes of wall time."""

import argparse
import runpy
import time
from datetime import date
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect

from backend.observations.official import Article
from backend.observations.runner import Observations

workspace = runpy.run_path(str(Path(__file__).with_name("workspace_roundtrip.py")))
calls = []


def scan(_self, url, query, token):
    token.check()
    calls.append((time.monotonic(), query["start"], query["end"]))
    seq = len(calls)
    return [
        Article("测试单位投资计划", "https://example.org/a", query["end"], "正文第" + str(seq) + "版"),
        Article("普通资讯", "https://example.org/note", query["end"], "应由规则剪枝"),
        Article("本次新增采购 " + str(seq), "https://example.org/" + str(seq), query["end"], "仅测试用"),
    ], "本地固定来源"


def check(page, base):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    workspace["navigate"](page, "大型集体资金意向观察")
    panel = page.locator("#funds-page")
    info = panel.locator("[data-note]")
    panel.get_by_label("复查间隔").select_option("15")
    panel.locator("[data-arm]").click()
    expect(info).to_contain_text("等待首次复查")
    print("Schedule active", info.inner_text(), flush=True)
    panel.locator("[data-trigger]").click()
    expect(info).to_contain_text("已复查 1 次", timeout=20000)
    expect(panel.locator("[data-history] option")).to_have_count(3)
    result = page.request.get(base + "/api/observations/funds/latest").json()["result"]
    assert len(result["items"]) == 2 and result["pruned_count"] == 1
    assert calls[-1][2] == date.today().isoformat()
    assert (date.fromisoformat(calls[-1][2]) - date.fromisoformat(calls[-1][1])).days == 14
    print("PASS immediate check, 15-day rolling range", info.inner_text(), flush=True)
    for i in range(args.periods):
        workspace["navigate"](page, "研究看板")
        deadline = time.monotonic() + 940
        while len(calls) < i + 2 and time.monotonic() < deadline:
            page.wait_for_timeout(2500)
        workspace["navigate"](page, "大型集体资金意向观察")
        expect(info).to_contain_text(f"已复查 {i + 2} 次", timeout=20000)
        expect(panel.locator("[data-history] option")).to_have_count(4 + i)
        expect(panel.locator(".observation-compare")).to_contain_text("多出 1 条，正文变化 1 条")
        elapsed = calls[-1][0] - calls[-2][0]
        assert 899 <= elapsed < 940, elapsed
        print("PASS automatic scan", i + 1, "seconds", round(elapsed, 2), info.inner_text(), flush=True)
    panel.locator("[data-disarm]").click()
    expect(info).to_contain_text("定时复查已停止")
    assert not page.request.get(base + "/api/observations/funds/schedule").json()["active"]
    assert not errors, errors
    print("PASS stop, calls", len(calls), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--periods", type=int, default=0)
    args = parser.parse_args()
    with patch.object(Observations, "_scan", scan):
        workspace["main"](check)
