"""Run a packaged backend with isolated data, no Python search path and only local fixtures."""

from argparse import ArgumentParser
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import requests


def run(exe, resources, root, seconds):
    env = {
        k: v
        for k, v in os.environ.items()
        if k in ("SYSTEMROOT", "COMSPEC", "TEMP", "TMP", "WINDIR", "LOCALAPPDATA", "USERPROFILE", "APPDATA")
    }
    env.update(
        MONITOR_DATA_DIR=str(root),
        MONITOR_RESOURCE_DIR=str(resources),
        MONITOR_DESKTOP="1",
        PATH=os.pathsep.join([str(Path(os.environ["SYSTEMROOT"]) / "System32"), os.environ["SYSTEMROOT"]]),
    )
    with (root / "test.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen([str(exe)], cwd=resources, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            start = monotonic()
            while True:
                output = (root / "test.log").read_text(encoding="utf-8", errors="replace")
                port = re.search(r"MONITOR_PORT=(\d+)", output)
                if port:
                    break
                assert process.poll() is None and monotonic() - start < 40, output[-900:]
                sleep(0.25)
            base = "http://127.0.0.1:" + port[1]
            session = requests.Session()
            session.trust_env = False

            def request(path, method="GET", payload=None):
                res = session.request(method, base + "/api/" + path, json=payload, timeout=5)
                res.raise_for_status()
                return res.json()

            sleep(1)
            print("Backend", request("health"), flush=True)
            assert request("health")["version"] == "2.2.0"
            assert request("settings")["resolved_storage_root"] == str(root / "storage")
            request(
                "settings",
                "PUT",
                dict(
                    tieba=dict(source_mode="example", guest_mode=True, forum="测试"),
                    crawl=dict(request_delay_seconds=0, interval_seconds=5),
                ),
            )
            request("crawl/start?platform=tieba", "POST")
            begin = monotonic()
            checks = 0
            marker = -1
            times = []
            while monotonic() - begin < seconds:
                current = monotonic()
                status = request("status")["crawl"]
                assert status["running"] and not status["last_error"], status
                assert len(status["recent"]) <= 40
                if status["cycles"]:
                    assert status["kept_total"] == 3
                    assert request("data/threads?platform=tieba&q=示例")["total"] == 3
                    assert not request("data/threads?platform=tieba&kind=real")["total"]
                    if checks % 30 == 0:
                        request("research/start", "POST", {"watches": [{"name": "示例"}]})
                        job = request("research/job")
                        until = monotonic() + 5
                        while job["state"] == "running" and monotonic() < until:
                            sleep(0.08)
                            job = request("research/job")
                        assert job["result"]["counts"]["examples"] == 3
                        assert job["result"]["rows"][0]["metrics"]["mentions"] == 0
                    checks += 1
                    times.append(round(1000 * (monotonic() - current), 2))
                    minute = int((current - begin) / 60)
                    if marker != minute:
                        marker = minute
                        print(
                            json.dumps(
                                dict(
                                    elapsed=round(current - begin),
                                    cycles=status["cycles"],
                                    checks=checks,
                                    kept=status["kept_total"],
                                    errors=status["failed"],
                                )
                            ),
                            flush=True,
                        )
                sleep(2)
            status = request("crawl/stop", "POST")["crawl"]
            assert not status["running"]
            assert status["cycles"] >= seconds // 7 and checks > 0
            assert len(list(root.glob("storage/tieba/output/*/*.md"))) == 3
            print(
                "PASS packaged backend",
                status["cycles"],
                "cycles",
                checks,
                "checks; p95 ms",
                sorted(times)[int(0.95 * len(times))],
                flush=True,
            )
        finally:
            process.terminate()
            process.wait(timeout=15)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("resources", type=Path)
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    resources = args.resources.resolve()
    with TemporaryDirectory() as temp:
        run(
            resources / "monitor-backend" / "monitor-backend.exe",
            resources,
            Path(temp).resolve(),
            args.seconds,
        )
