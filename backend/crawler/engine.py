"""持续爬取引擎：按轮次循环拉取新帖 → 剪枝 → 落盘各工序数据。

与平台解耦：只通过 PlatformAdapter 接口（注册表获取）访问平台；
与剪枝解耦：剪枝规则在 cleaning.CleaningPipeline；OCR 在 ocr 包；输出在 output 包。
"""
from __future__ import annotations

import threading
import time
import traceback
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from backend.cleaning.archive import PrunedArchive
from backend.cleaning.pipeline import CleaningPipeline, Decision
from backend.core.bbcode import strip_bbcode
from backend.core.io_utils import now_iso, read_json, read_jsonl, write_json
from backend.core.settings import SettingsStore
from backend.crawler.timeline import CrawlTimeline
from backend.ocr.stage import enrich_record_with_ocr
from backend.output.exporter import CAPTURE_VERSION, export_thread
from backend.platforms.base import PlatformSourceUnavailable
from backend.platforms.registry import get_adapter
from backend.storage.manager import StorageManager

IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")


@dataclass
class CrawlStatus:
    running: bool = False
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    last_cycle_at: Optional[float] = None
    cycles: int = 0
    kept_total: int = 0
    pruned_total: int = 0
    seen_total: int = 0
    current: str = ""
    last_error: str = ""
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
        self._stop = threading.Event()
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

    def start(self, platform: str | None = None) -> dict:
        with self._lock:
            if self.running:
                return self.snapshot()
            self._stop.clear()
            self._target = platform
            platforms = self._active_platforms(self.settings_store.load())
            started_at = time.time()
            self._status = CrawlStatus(running=True, started_at=started_at, platforms=platforms)
            self._timeline = CrawlTimeline(started_at)
            self._thread = threading.Thread(target=self._loop, name="crawl-engine", daemon=True)
            self._thread.start()
        return self.snapshot()

    def stop(self, wait_seconds: float = 5.0) -> dict:
        self._stop.set()
        self._wake.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=wait_seconds)
        with self._lock:
            self._status.running = self.running
        return self.snapshot()

    def refresh_settings(self) -> None:
        self._wake.set()

    # ---------- 状态辅助 ----------
    def _set_current(self, text: str) -> None:
        with self._lock:
            self._status.current = text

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
            self._status.platform_errors[platform] = message
            self._status.last_error = f"[{platform}] {message}"

    def _clear_platform_error(self, platform: str) -> None:
        with self._lock:
            self._status.platform_errors.pop(platform, None)
            self._status.last_error = ""

    # ---------- 主循环 ----------
    def _loop(self) -> None:
        try:
            self._wait_for_login()
            self._crawl_until_stopped()
        except Exception as exc:
            with self._lock:
                self._status.last_error = f"{type(exc).__name__}：{exc}"
        finally:
            with self._lock:
                self._status.running = False
                self._status.finished_at = time.time()
                self._status.current = ""

    def _wait_for_login(self) -> None:
        settings = self.settings_store.load()
        adapters = []
        for platform in self._active_platforms(settings):
            if self._stop.is_set():
                return
            try:
                adapter = get_adapter(platform, self.settings_store)
                if not adapter.requires_login(settings):
                    continue
                login = adapter.login_status()
                if not login.logged_in and login.state != "pending":
                    adapter.start_login()
                adapters.append(adapter)
            except Exception as exc:
                self._set_platform_error(platform, str(exc))
        while not self._stop.is_set():
            settings = self.settings_store.load()
            pending = [
                adapter.display_name for adapter in adapters
                if adapter.requires_login(settings) and adapter.login_status().state == "pending"
            ]
            if not pending:
                return
            self._set_current("等待平台登录 · " + "、".join(pending))
            self._stop.wait(0.5)

    def _crawl_until_stopped(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                if not self._run_cycle():
                    return
            except Exception as exc:
                with self._lock:
                    self._status.last_error = f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=4)}"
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
            self._wake.wait(interval)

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
        platforms = self._active_platforms(settings)
        with self._lock:
            self._status.platforms = platforms
        for platform_name in platforms:
            if self._stop.is_set():
                break
            ready = False
            try:
                self._clear_platform_error(platform_name)
                adapter = get_adapter(platform_name, self.settings_store)
                if adapter.requires_login(settings):
                    login = adapter.login_status()
                    if not login.logged_in:
                        raise RuntimeError(login.message or "尚未登录")
                ready = True
                self._run_platform(adapter, settings, storage, pipeline, limit)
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
        exported = {}
        for row in read_jsonl(storage.output_index_path(platform_name)):
            if row.get("tid") and row.get("output_path") and not row.get("summary_only"):
                exported[str(row["tid"])] = row

        def save_state() -> None:
            state["seen"] = seen
            state["updated_at"] = now_iso()
            write_json(state_path, state)

        candidate_budget = max(limit * 5, 50)
        summaries = adapter.list_threads(limit=candidate_budget)
        if not summaries:
            raise RuntimeError("本轮未从页面解析出帖子列表")

        platform_cfg = settings.get(platform_name) or {}
        download_images = bool(platform_cfg.get("download_images", True))
        delay = float((settings.get("crawl") or {}).get("request_delay_seconds", 1.0) or 0.0)
        ocr_enabled = bool((settings.get("ocr") or {}).get("enabled", True))

        processed = 0
        for summary in summaries:
            if self._stop.is_set() or processed >= limit:
                break
            tid_key = str(summary.tid)
            previous = seen.get(tid_key)
            if (pipeline.enabled and isinstance(previous, dict) and previous.get("status") == "skipped"
                    and previous.get("rules") == pipeline.rules):
                continue
            output = exported.get(tid_key)
            already_exported = output is not None and Path(output["output_path"]).is_file()
            if already_exported and output.get("capture_version") == CAPTURE_VERSION:
                if not isinstance(previous, dict) or previous.get("status") != "kept":
                    seen[tid_key] = {"status": "kept", "ts": now_iso()}
                continue

            self._set_current(f"{platform_name} · {(summary.subject or str(summary.tid))[:48]}")

            # 剪枝 0：标题预过滤（命中则连详情都不抓）
            decision = pipeline.pre_filter(summary)
            if not decision.keep:
                self._mark_skipped(archive, platform_name, seen, tid_key, summary, decision, pipeline.rules)
                save_state()
                processed += 1
                continue

            processed += 1
            # 抓取详情，留存原始数据后再判断是否需要下载图片。
            try:
                record = adapter.fetch_thread(summary)
                if self._stop.is_set():
                    break
                if not record.posts or record.summary_only:
                    raise ValueError("没有获取到帖子正文或楼层内容")
                decision = pipeline.filter_record(record)
                if record.prune_reason:
                    decision = Decision(keep=False, stage="来源筛选", reason=record.prune_reason)
                if not decision.keep:
                    self._mark_skipped(archive, platform_name, seen, tid_key, record, decision, pipeline.rules)
                    save_state()
                    continue
                write_json(storage.raw_thread_path(platform_name, record.tid), record.to_dict())
                self._save_kept_record(adapter, record, storage, settings, download_images, ocr_enabled)
            except Exception as exc:
                seen[tid_key] = {
                    "status": "kept" if already_exported else "error",
                    "error": f"{type(exc).__name__}: {exc}",
                    "ts": now_iso(),
                }
                self._set_platform_error(platform_name, f"处理帖子 {summary.tid} 失败：{exc}")
                save_state()
                continue

            seen[tid_key] = {"status": "kept", "ts": now_iso()}
            self._count_result(kept=True)
            save_state()

            if delay > 0 and self._stop.wait(delay):
                break

        save_state()

    def _save_kept_record(self, adapter, record, storage, settings, download_images, ocr_enabled):
        if download_images:
            self._download_images(adapter, record, storage, settings)
            write_json(storage.raw_thread_path(record.platform, record.tid), record.to_dict())

        cleaned = record.to_dict()
        for post in cleaned["posts"]:
            post["content"] = strip_bbcode(post["content"])
        write_json(
            storage.cleaned_thread_path(record.platform, record.tid),
            {"thread": cleaned, "filter": {"keyword": ""}, "cleaned_at": now_iso()},
        )
        if ocr_enabled:
            enrich_record_with_ocr(record, storage, settings)
        write_json(storage.ocr_thread_path(record.platform, record.tid), record.to_dict())
        export_thread(record, storage, settings)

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

    def _download_images(self, adapter, record, storage: StorageManager, settings: dict) -> None:
        ocr_cfg = settings.get("ocr") or {}
        raw_max = ocr_cfg.get("max_images_per_thread")
        max_images = 100 if raw_max is None else int(raw_max)
        if max_images <= 0:
            return

        downloaded = 0
        for post_index, post in enumerate(record.posts):
            for index, image in enumerate(post.images):
                if downloaded >= max_images:
                    return
                url = (image.url or "").strip()
                if not url:
                    continue
                suffix = Path(url.split("?")[0]).suffix.lower()
                if suffix not in IMAGE_SUFFIXES:
                    suffix = ".jpg"
                dest = storage.raw_image_dir(record.platform, record.tid) / f"{post_index}_{post.pid}_{index}{suffix}"

                if dest.exists():
                    try:
                        if dest.stat().st_size > 0:
                            image.local_path = str(dest)
                            downloaded += 1
                            continue
                    except OSError:
                        pass

                if adapter.fetch_image(url, dest):
                    try:
                        ok = dest.is_file() and dest.stat().st_size > 0
                    except OSError:
                        ok = False
                    if ok:
                        image.local_path = str(dest)
                        downloaded += 1
