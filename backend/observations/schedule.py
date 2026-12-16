"""One explicit, session-only rolling observation per mode. No daemon survives the app."""

from datetime import date
from threading import RLock, Timer
from time import time

from backend.core.jobs import Cancellation, JobStopped
from backend.observations.runner import ObservationBusy


def roll(query, today):
    span = date.fromisoformat(query["end"]) - date.fromisoformat(query["start"])
    if span.days < 0 or span.days >= 366:
        raise ValueError("定时复查仅支持 1 至 366 天的查询范围")
    return {**query, "start": (today - span).isoformat(), "end": today.isoformat()}


class Schedule:
    def __init__(self, mode, settings, observations, *, timer=Timer):
        self.mode = mode
        self.settings = settings
        self.observations = observations
        self.timer_factory = timer
        self.lock = RLock()
        self.timer = None
        self.generation = 0
        self.token = None
        self.state = {"active": False, "running": False, "note": ""}

    def snapshot(self):
        with self.lock:
            if self.state["active"] and self.root != self.settings.storage_root_path():
                self.stop("保存目录已更改，复查已停止")
            return dict(self.state)

    def arm(self, query, root, minutes, label):
        window = roll(query, date.today())
        with self.lock:
            if self.state["active"] or self.token is not None:
                raise ValueError("请先停止当前复查计划")
            if root != self.settings.storage_root_path():
                raise ValueError("保存目录已变化，请重新选择记录")
            self.root = root
            self.query = query
            self.state = {
                "active": True,
                "running": False,
                "label": label,
                "minutes": minutes,
                "runs": 0,
                "failures": 0,
                "note": "等待首次复查",
                "days": (date.fromisoformat(window["end"]) - date.fromisoformat(window["start"])).days + 1,
            }
            self._wait(minutes * 60)
            return self.snapshot()

    def _wait(self, seconds):
        self.generation += 1
        if self.timer:
            self.timer.cancel()
        self.state["next_at"] = time() + seconds
        self.timer = self.timer_factory(seconds, self._execute, args=(self.generation,))
        self.timer.daemon = True
        self.timer.start()

    def trigger(self):
        with self.lock:
            if not self.state["active"] or self.token:
                raise ValueError("没有等待中的复查计划")
            self._wait(0)
            return self.snapshot()

    def stop(self, note="定时复查已停止"):
        with self.lock:
            self.generation += 1
            if self.timer:
                self.timer.cancel()
                self.timer = None
            if self.token:
                self.token.event.set()
            self.state.update(active=False, next_at=None, note=note)
            return self.snapshot()

    def _execute(self, generation):
        with self.lock:
            if generation != self.generation or not self.snapshot()["active"] or self.token:
                return
            self.timer = None
            self.state.update(running=True, next_at=None, note="正在复查")
            self.token = token = Cancellation()
        result = None
        failed = False
        try:
            query = roll(self.query, date.today())
            result = self.observations.run(self.mode, query, token, expected_root=self.root)
            n = len(result["items"])
            delta = result.get("comparison", {})
            note = f"采集 {n} 条"
            if delta:
                note += f" · 多出 {delta['new']} 条 · 正文变化 {delta['changed']} 条"
            errors = sum(row["status"] in {"error", "partial"} for row in result["sources"])
            if errors:
                note += f" · {errors} 个来源有错误"
                failed = errors == len(result["sources"])
        except JobStopped:
            note = "复查已取消"
        except ObservationBusy:
            note = "本轮有其他任务，已跳过"
        except Exception as exc:
            note = "复查失败，" + str(exc)[:160]
            failed = True
        with self.lock:
            self.token = None
            self.state["running"] = False
            if generation != self.generation or not self.snapshot()["active"]:
                return
            self.state["note"] = note
            if result:
                self.state["last_id"] = result["id"]
                self.state["runs"] += 1
            self.state["failures"] = self.state["failures"] + 1 if failed else 0
            if self.state["failures"] >= 3:
                self.stop("连续三次复查失败，已停止。" + note)
                return
            self._wait(self.state["minutes"] * 60)
