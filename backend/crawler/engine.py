"""持续爬取引擎：按轮次循环拉取新帖 → 剪枝 → 落盘各工序数据。

与平台解耦：只通过 PlatformAdapter 接口（注册表获取）访问平台；
与剪枝解耦：剪枝规则在 cleaning.CleaningPipeline；OCR 在 ocr 包；输出在 output 包。
"""
from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Optional

from backend.cleaning.archive import PrunedArchive
from backend.cleaning.exceptions import KeepList, identity
from backend.cleaning.pipeline import CleaningPipeline, Decision
from backend.core.io_utils import now_iso, read_json, write_json
from backend.core.jobs import Cancellation, JobStopped
from backend.core.settings import SettingsStore
from backend.crawler.timeline import CrawlTimeline
from backend.crawler.capture import save_capture
from backend.crawler.updates import plan_scan, reply_checkpoint
from backend.storage.library import ThreadLibrary
from backend.platforms.base import PlatformLoginRequired, PlatformSourceUnavailable, PlatformTemporaryError
from backend.platforms.registry import get_adapter
from backend.storage.manager import StorageManager


@dataclass
class CrawlStatus:
    running: bool = False
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    last_cycle_at: Optional[float] = None
    cycles: int = 0
    once: bool = False
    completed: bool = False
    remaining: int = 0
    kept_total: int = 0
    updated_total: int = 0
    added_replies: int = 0
    recent: list[dict] = field(default_factory=list)
    pruned_total: int = 0
    seen_total: int = 0
    current: str = ""
    matched: int = 0
    discovered: int = 0
    duplicates: int = 0
    failed: int = 0
    next_cycle_at: float | None = None
    stopping: bool = False
    last_error: str = ""
    retry: int = 0
    platform_errors: dict = field(default_factory=dict)
    platforms: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["platform_errors"] = dict(self.platform_errors)
        return data


class CrawlEngine:
    def __init__(self, settings_store: SettingsStore):
        self.settings_store = settings_store
        self._thread: Optional[threading.Thread] = None
        self.token = Cancellation()
        self._stop = self.token.event
        self._wake = threading.Event()
        self._lock = threading.RLock()
        self._status = CrawlStatus()
        self._timeline: CrawlTimeline | None = None
        self._target: str | None = None

    # ---------- 生命周期 ----------
    @property
    def running(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    def snapshot(self) -> dict:
        with self._lock:
            data = self._status.to_dict()
            data["running"] = self.running
            data["timeline"] = self._timeline.snapshot() if self._timeline is not None else None
            return data

    def start(self, platform: str | None = None, *, once: bool = False) -> dict:
        with self._lock:
            if self.running:
                return self.snapshot()
            self._stop.clear()
            self._target = platform
            platforms = self._active_platforms(self.settings_store.load())
            started_at = time.time()
            self._status = CrawlStatus(running=True, started_at=started_at, platforms=platforms, once=once)
            self._timeline = CrawlTimeline(started_at)
            self._thread = threading.Thread(target=self._loop, name="crawl-engine", daemon=True)
            self._thread.start()
        return self.snapshot()

    def stop(self, wait_seconds: float = 0.3) -> dict:
        with self._lock:
            self._stop.set()
            self._status.stopping = self.running
        self._wake.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=wait_seconds)
        with self._lock:
            self._status.running = self.running
        return self.snapshot()

    def scan_now(self) -> bool:
        with self._lock:
            if not self.running or self._stop.is_set() or not self._status.next_cycle_at:
                return False
            self._status.next_cycle_at = None
            self._wake.set()
            return True

    def refresh_settings(self) -> None:
        self._wake.set()

    # ---------- 状态辅助 ----------
    def _set_current(self, text: str) -> None:
        with self._lock:
            self._status.current = text

    def _event(self, platform: str, kind: str, message: str, tid=None):
        with self._lock:
            events = self._status.recent
            events.insert(0, {"time": time.time(), "platform": platform, "kind": kind,
                              "message": message[:260], "tid": tid})
            del events[40:]

    def _count_result(self, *, kept: bool) -> None:
        with self._lock:
            if kept:
                self._status.kept_total += 1
            else:
                self._status.pruned_total += 1
            self._status.seen_total += 1
            if self._timeline is not None:
                self._timeline.record(time.time(), self._status.kept_total, self._status.pruned_total)

    def _set_platform_error(self, platform: str, message: str) -> None:
        with self._lock:
            self._event(platform, "error", message)
            self._status.platform_errors[platform] = message
            self._status.last_error = f"[{platform}] {message}"

    def _clear_platform_error(self, platform: str) -> None:
        with self._lock:
            self._status.platform_errors.pop(platform, None)
            self._status.last_error = ""

    # ---------- 主循环 ----------
    def _loop(self) -> None:
        try:
            self._crawl_until_stopped()
        except JobStopped:
            pass
        except Exception as exc:
            with self._lock:
                self._status.last_error = f"{type(exc).__name__}：{exc}"
        finally:
            with self._lock:
                self._status.running = False
                self._status.remaining = 0
                self._status.stopping = False
                self._status.next_cycle_at = None
                self._status.finished_at = time.time()
                self._status.current = ""

    def _ensure_login(self, adapter, settings, renew=False):
        if not adapter.requires_login(settings):
            return
        self.token.check()
        login = adapter.login_status()
        if login.logged_in and not renew:
            return
        self._set_current(("重新登录" if renew else "等待登录") + " · " + adapter.display_name)
        if login.state != "pending":
            login = adapter.start_login()
        while login.state == "pending":
            if self._stop.wait(0.3):
                adapter.cancel_login()
                raise JobStopped()
            login = adapter.login_status()
        self.token.check()
        if not login.logged_in:
            raise PlatformSourceUnavailable(login.message or "登录已取消")

    def _crawl_until_stopped(self) -> None:
        failures = 0
        while not self._stop.is_set():
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                with self._lock:
                    self._status.retry = 0
                success = self._run_cycle()
                if not success:
                    if self._status.once or not self._transient:
                        return
                    if failures >= 3:
                        self._set_platform_error(self._transient, "连续三次重试仍未恢复，请检查网络后重新启动")
                        return
                    failures += 1
                    with self._lock:
                        self._status.retry = failures
                        self._status.remaining = 0
                else:
                    failures = 0
                    if self._status.once:
                        with self._lock:
                            self._status.completed = not self._stop.is_set()
                        return
            except JobStopped:
                raise
            except Exception as exc:
                with self._lock:
                    self._status.last_error = f"{type(exc).__name__}: {exc}"
                return
            finally:
                with self._lock:
                    self._status.cycles += 1
                    self._status.last_cycle_at = time.time()
                    self._status.current = ""
            try:
                settings = self.settings_store.load()
                crawl_cfg = settings.get("crawl") or {}
                interval = max(5.0, float(crawl_cfg.get("interval_seconds", 120) or 120))
            except Exception:
                interval = 120.0
            with self._lock:
                if failures:
                    interval = max(interval, 15 * (2 ** (failures - 1)))
                self._status.next_cycle_at = time.time() + interval
            self._wake.wait(interval)
            with self._lock:
                self._status.next_cycle_at = None

    @staticmethod
    def _enabled_platforms(settings: dict) -> list[str]:
        platforms = settings.get("platforms") or {}
        enabled = platforms.get("enabled") if isinstance(platforms, dict) else platforms
        return enabled if isinstance(enabled, list) else ["nga"]

    def _active_platforms(self, settings: dict) -> list[str]:
        return [self._target] if self._target else self._enabled_platforms(settings)

    def _run_cycle(self) -> bool:
        settings = self.settings_store.load()
        crawl_cfg = settings.get("crawl") or {}
        storage = StorageManager(self.settings_store.storage_root_path(settings))
        pipeline = CleaningPipeline(settings)

        limit = int(crawl_cfg.get("max_threads_per_cycle", 20) or 20)

        can_crawl = False
        self._transient = ""
        platforms = self._active_platforms(settings)
        with self._lock:
            self._status.platforms = platforms
        for platform_name in platforms:
            if self._stop.is_set():
                break
            ready = False
            try:
                self._clear_platform_error(platform_name)
                with self._lock:
                    self._status.discovered = self._status.matched = self._status.duplicates = 0
                adapter = get_adapter(platform_name, self.settings_store)
                for attempt in range(2):
                    self._ensure_login(adapter, settings, renew=bool(attempt))
                    self._set_current(f"正在搜索 · {adapter.display_name}")
                    try:
                        with adapter.scan(settings, self.token, self._set_current):
                            self._run_platform(adapter, settings, storage, pipeline, limit)
                        ready = True
                        break
                    except PlatformLoginRequired:
                        if attempt or not adapter.requires_login(settings):
                            raise
                        self._set_current("平台要求重新登录")
            except JobStopped:
                raise
            except PlatformTemporaryError as exc:
                self._transient = platform_name
                self._set_platform_error(platform_name, str(exc))
            except PlatformSourceUnavailable as exc:
                ready = False
                self._set_platform_error(platform_name, str(exc))
            except Exception as exc:
                self._set_platform_error(platform_name, f"{type(exc).__name__}: {exc}")
            can_crawl |= ready
        return can_crawl

    # ---------- 单平台单轮 ----------
    def _run_platform(
        self,
        adapter,
        settings: dict,
        storage: StorageManager,
        pipeline: CleaningPipeline,
        limit: int,
    ) -> None:
        platform_name = adapter.name
        storage.ensure_layout(platform_name)
        archive = PrunedArchive(storage.root, settings)
        state_path = storage.state_path(platform_name)
        state = read_json(state_path, default={})
        if not isinstance(state, dict):
            state = {}
        seen = state.get("seen") if isinstance(state.get("seen"), dict) else {}
        def save_state() -> None:
            state["seen"] = seen
            state["updated_at"] = now_iso()
            write_json(state_path, state)

        platform_cfg = settings.get(platform_name) or {}
        keywords = [word.strip().casefold() for word in platform_cfg.get("title_keyword", "").split("|")
                    if word.strip()]
        candidate_budget = max(limit * 5, 50 * int(settings.get("crawl", {}).get("pages_per_scan", 1)))
        summaries = adapter.list_threads(limit=candidate_budget)
        if not summaries:
            raise RuntimeError("本轮未从页面解析出帖子列表")

        with self._lock:
            self._status.discovered = len(summaries)
            if keywords:
                summaries = [row for row in summaries if any(word in row.subject.casefold() for word in keywords)]
            self._status.matched = len(summaries)
            self._status.duplicates = 0
        # A change of content kind must also release items excluded by that source filter.
        rules = {**pipeline.rules, "content_kind": platform_cfg.get("content_kind", "")}
        exceptions = KeepList(storage.root).load()
        bypass = {str(row.tid) for row in summaries if platform_name + "/" + identity(row.tid) in exceptions}
        prior = seen if not bypass else {k:v for k,v in seen.items() if k not in bypass or not isinstance(v,dict) or v.get("status")!="skipped"}
        work, duplicates = plan_scan(summaries, ThreadLibrary(storage, platform_name), prior, platform_cfg,
                                     rules if pipeline.enabled else None, limit, self._status.cycles)
        with self._lock:
            self._status.duplicates = duplicates
            self._status.remaining = len(work)
        self._event(platform_name, "scan", f"发现 {self._status.discovered} 帖，匹配 {len(summaries)} 帖，"
                    f"去重 {duplicates} 帖，本轮安排 {len(work)} 帖")
        delay = float((settings.get("crawl") or {}).get("request_delay_seconds", 1.0) or 0.0)
        for index, item in enumerate(work):
            self.token.check()
            summary = item.summary
            tid_key = str(summary.tid)
            title = summary.subject or tid_key
            with self._lock:
                self._status.remaining = len(work) - index
            self._set_current(f"{index + 1}/{len(work)} · {title[:56]}")
            decision = Decision() if tid_key in bypass else pipeline.pre_filter(summary)
            if not decision.keep:
                self._mark_skipped(archive, platform_name, seen, tid_key, summary, decision, rules)
                save_state()
                continue

            try:
                record = adapter.fetch_thread(summary)
                self.token.check()
                if not record.posts or record.summary_only:
                    raise ValueError("没有获取到帖子正文或楼层内容")
                decision = Decision() if tid_key in bypass else pipeline.filter_record(record)
                if record.prune_reason:
                    decision = Decision(keep=False, stage="来源筛选", reason=record.prune_reason)
                if not decision.keep:
                    self._mark_skipped(archive, platform_name, seen, tid_key, record, decision, rules)
                else:
                    added = save_capture(adapter, item, record, storage, settings, self.token, self._set_current)
                    seen[tid_key] = {"status": "kept", "ts": now_iso(),
                                     "reply_checkpoint": reply_checkpoint(summary, platform_cfg)}
                    if item.previous:
                        with self._lock:
                            self._status.updated_total += int(added > 0)
                            self._status.added_replies += added
                        detail = f"补入 {added} 层" if added else "当前页数范围内无新回复"
                        self._event(platform_name, "update", f"{detail} · {title}", summary.tid)
                    else:
                        self._count_result(kept=True)
                        self._event(platform_name, "kept", f"{len(record.posts)} 层 · {record.subject}", summary.tid)
            except (JobStopped, PlatformLoginRequired, PlatformTemporaryError):
                raise
            except Exception as exc:
                self.token.check()
                with self._lock:
                    self._status.failed += 1
                seen[tid_key] = {
                    "status": "kept" if item.previous else "error",
                    "error": f"{type(exc).__name__}: {exc}",
                    "ts": now_iso(),
                }
                self._set_platform_error(platform_name, f"处理帖子 {summary.tid} 失败：{exc}")
            save_state()
            if index + 1 < len(work) and delay > 0 and self._stop.wait(delay):
                break

        with self._lock:
            self._status.remaining = 0
        if not work and not state_path.exists():
            save_state()

    def _mark_skipped(
        self,
        archive: PrunedArchive,
        platform: str,
        seen: dict,
        tid_key: str,
        summary,
        decision,
        rules: dict,
    ) -> None:
        archive.save("topics", platform, summary.subject, summary.url, reason=decision.reason,
                     stage=decision.stage, captured=summary.to_dict(), key=tid_key)
        seen[tid_key] = {
            "status": "skipped",
            "rules": rules,
            "ts": now_iso(),
        }
        self._count_result(kept=False)
        self._event(platform, "pruned", f"{decision.reason} · {summary.subject}")
