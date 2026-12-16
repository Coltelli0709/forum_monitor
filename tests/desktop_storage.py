"""Exercise a copy of the Windows release without changing the installed profile."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from time import monotonic, sleep
from urllib.request import urlopen
from uuid import uuid4

from playwright.sync_api import sync_playwright


def wait(read):
    until = monotonic() + 45
    while monotonic() < until:
        try:
            value = read()
            if value:
                return value
        except (FileNotFoundError, IndexError, ConnectionError):
            pass
        sleep(0.25)
    raise AssertionError("Startup timed out")


def check(original):
    workspace = Path(__file__).resolve().parents[1] / "version" / ".build" / "desktop-check" / uuid4().hex
    home = workspace / "目录版 验证"
    shutil.copytree(original.parent, home, ignore=shutil.ignore_patterns("data"))
    scratch = workspace / "tmp"
    scratch.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("MONITOR_", "PYTHON", "PORTABLE_"))}
    env.update(TEMP=str(scratch), TMP=str(scratch), PATH=os.pathsep.join([env["SYSTEMROOT"], env["SYSTEMROOT"] + r"\System32"]))
    exe = str(home / original.name)
    data = home / "data"
    server_log = data / "backend.log"
    session = data / ".runtime" / "session" / "DevToolsActivePort"
    print("Isolated copy", home)
    with sync_playwright() as pw:
        process = subprocess.Popen([exe, "--remote-debugging-port=0"], cwd=workspace, env=env)
        try:
            port = wait(lambda: re.search(r"MONITOR_PORT=(\d+)", server_log.read_text("utf-8")))[1]
            base = "http://127.0.0.1:" + port
            dev = wait(lambda: session.read_text().splitlines()[0])
            wait(lambda: "GET /api/status" in server_log.read_text("utf-8"))
            browser = pw.chromium.connect_over_cdp("http://127.0.0.1:" + dev)
            page = wait(lambda: next((p for ctx in browser.contexts for p in ctx.pages if p.url.startswith(base)), None))
            with urlopen(base + "/api/settings", timeout=10) as response:
                actual = Path(json.load(response)["resolved_storage_root"])
            assert actual.resolve() == (data / "storage").resolve(), actual
            assert (data / ".runtime" / "tmp").is_dir()
            second = subprocess.run([exe], cwd=workspace, env=env, timeout=12)
            assert second.returncode == 0 and process.poll() is None
            assert page.locator("#mode-nav").is_visible()
            page.evaluate("window.close()")
            assert process.wait(15) == 0
            print("PASS default storage, browser profile, second launch, shutdown", actual)
        finally:
            if process.poll() is None:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], check=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    check(parser.parse_args().exe.resolve())
