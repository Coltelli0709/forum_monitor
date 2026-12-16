"""Low latency tests for timing, cancellation and retry decisions."""

import os
from datetime import date
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import Mock, patch

from backend.core.models import ThreadSummary
from backend.core.settings import SettingsStore
from backend.crawler.engine import CrawlEngine
from backend.observations.schedule import Schedule, roll
from backend.platforms.base import PlatformLoginRequired, PlatformTemporaryError
from backend.platforms.registry import get_adapter


def wait(condition):
    deadline = monotonic() + 5
    while not condition() and monotonic() < deadline:
        sleep(0.02)
    assert condition()


class ReliabilityTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with patch.dict(os.environ, MONITOR_DATA_DIR=tmp.name):
            self.store = SettingsStore()
        self.store.update(
            {
                "nga": {"guest_mode": True, "title_keyword": "GPU | 显卡"},
                "crawl": {"interval_seconds": 5, "request_delay_seconds": 0},
            }
        )
        self.engine = CrawlEngine(self.store)
        self.adapter = get_adapter("nga", self.store)
        self.addCleanup(self.engine.stop)

    def test_retry_then_recovery_and_keyword_list(self):
        rows = [ThreadSummary("nga", "7", i, title) for i, title in enumerate(["CPU", "gpu", "新显卡"], 1)]
        with (
            patch.object(self.adapter, "list_threads", side_effect=[PlatformTemporaryError("超时"), rows]),
            patch.object(self.adapter, "fetch_thread", side_effect=ValueError("内容不可用")) as read,
        ):
            self.engine.start("nga")
            wait(lambda: self.engine.snapshot()["retry"] == 1 and self.engine.snapshot()["next_cycle_at"])
            self.assertTrue(self.engine.scan_now())
            wait(lambda: self.engine.snapshot()["cycles"] == 2)
            self.assertEqual(read.call_count, 2)
            self.assertEqual(self.engine.snapshot()["retry"], 0)
            self.assertEqual(self.engine.snapshot()["matched"], 2)

    def test_network_retry_limit_and_manual_stop(self):
        with patch.object(self.adapter, "list_threads", side_effect=PlatformTemporaryError("断网")) as read:
            self.engine.start("nga")
            for t in range(1, 4):
                wait(lambda: self.engine.snapshot()["retry"] == t and self.engine.snapshot()["next_cycle_at"])
                self.assertTrue(self.engine.scan_now())
            wait(lambda: not self.engine.running)
            self.assertEqual(read.call_count, 4)
            self.assertIn("连续三次", self.engine.snapshot()["last_error"])
            self.engine.start("nga")
            wait(lambda: self.engine.snapshot()["next_cycle_at"])
            self.assertFalse(self.engine.stop(2)["running"])
            self.assertIsNone(self.engine.snapshot()["next_cycle_at"])

    def test_no_retry_for_single_round_or_access_challenge(self):
        for once, error in (
            (True, PlatformTemporaryError("超时")),
            (False, PlatformLoginRequired("需要验证")),
        ):
            with patch.object(self.adapter, "list_threads", side_effect=error) as read:
                self.engine.start("nga", once=once)
                wait(lambda: not self.engine.running)
                self.assertEqual(read.call_count, 1)
                self.assertEqual(self.engine.snapshot()["retry"], 0)
                self.assertFalse(self.engine.snapshot()["completed"])

    def test_schedule_cancels_on_directory_change_and_skips_stale_trigger(self):
        observer = Mock()
        plan = Schedule("funds", self.store, observer, timer=Mock())
        query = {"start": "2024-02-28", "end": "2024-03-01"}
        self.assertEqual(roll(query, date(2025, 3, 1))["start"], "2025-02-27")
        plan.arm(query, self.store.storage_root_path(), 15, "测试")
        old = plan.generation
        plan.trigger()
        plan._execute(old)
        observer.run.assert_not_called()
        self.store.update({"storage_root": "new"})
        plan._execute(plan.generation)
        self.assertFalse(plan.snapshot()["active"])
        observer.run.assert_not_called()

    def test_schedule_failure_cutoff(self):
        observer = Mock()
        observer.run.side_effect = OSError("失败")
        plan = Schedule("people", self.store, observer, timer=Mock())
        plan.arm({"start": "2025-01-01", "end": "2025-01-10"}, self.store.storage_root_path(), 15, "测试")
        for n in range(3):
            self.assertTrue(plan.snapshot()["active"])
            plan._execute(plan.generation)
            self.assertEqual(plan.snapshot()["failures"], n + 1)
        self.assertFalse(plan.snapshot()["active"])
        self.assertEqual(observer.run.call_count, 3)
