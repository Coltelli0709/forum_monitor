"""Research metrics must be explainable and safe to pass between projects."""

from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from pydantic import ValidationError

from backend.core.io_utils import read_json, write_json
from backend.core.jobs import Cancellation
from backend.core.models import ImageRef, Post, ThreadRecord
from backend.output.exporter import export_thread
from backend.output.observations import persist_observation
from backend.output.research import export_result, strategy
from backend.research.analysis import analyze, tone
from backend.research.query import Query, Watch
from backend.storage.manager import StorageManager


class ResearchTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.storage = StorageManager(self.root)
        self.today = date.today()
        self.query = Query(
            watches=[Watch(name="测试公司", symbol="000001.sz", aliases=["主机X", "GPU"], exclude=["二手"])],
            days=3,
        )

    def post(self, text, days=0, ocr=""):
        return Post(
            content=text,
            captured_at=(self.today - timedelta(days=days)).isoformat() + "T12:00:00",
            author="不可导出",
            images=[ImageRef(ocr_text=ocr)] if ocr else [],
        )

    def thread(self, *posts, tid=1, kind="public", title="测试帖子"):
        for i, p in enumerate(posts):
            p.lou = i
        record = ThreadRecord(
            "nga", "7", tid, title, posts=list(posts), source_kind=kind, url="https://example.org/1"
        )
        write_json(self.storage.ocr_thread_path("nga", tid), record.to_dict())
        export_thread(record, self.storage)

    def run_query(self, **options):
        return analyze(self.root, self.query.model_copy(update=options), Cancellation())

    def test_deduplicate_scope_dates_and_quotes(self):
        self.thread(
            self.post("开心", 4),
            self.post("主机X 新品发布！好评。", 1),
            self.post("主机ｘ新品发布好评"),
            self.post("二手主机X 不推荐"),
            self.post("[quote]主机X[/quote] 一般"),
            self.post("eGPU"),
            self.post("GPU 很期待", 4),
            self.post("今天", ocr="测试公司签约"),
            self.post("主机X 超预期", -1),
        )
        self.thread(self.post("主机X 测试"), tid=2, kind="example")
        result = self.run_query()
        row = result["rows"][0]
        self.assertEqual(row["metrics"]["mentions"], 3)
        self.assertEqual(row["metrics"]["unique"], 2)
        self.assertEqual(row["metrics"]["positive"], 1)
        self.assertEqual(row["metrics"]["capital"], 1)
        self.assertEqual(row["metrics"]["products"], 1)
        self.assertEqual(row["metrics"]["previous"], 1)
        self.assertEqual(row["trend"], [0, 1, 1])
        self.assertEqual(row["excluded"], 1)
        self.assertEqual(row["evidence"][1]["copies"], 2)
        self.assertEqual(result["counts"]["examples"], 1)
        self.assertEqual(self.run_query(include_ocr=False)["rows"][0]["metrics"]["unique"], 1)
        self.assertEqual(self.run_query(channels=["funds"])["rows"][0]["metrics"]["unique"], 0)

    def test_do_not_count_a_reply_just_because_title_matches(self):
        self.thread(self.post("正文"), self.post("不相关"), title="主机X 发售")
        row = self.run_query()["rows"][0]
        self.assertEqual(row["metrics"]["unique"], 1)
        self.assertEqual(row["evidence"][0]["origin"], "主帖")

    def test_observation_same_url_once_and_no_sentiment(self):
        for i in (1, 2):
            persist_observation(
                self.root / "observations" / "funds",
                "funds",
                {
                    "id": f"{i:012x}",
                    "completed_at": (self.today - timedelta(days=2 - i)).isoformat() + "T12:00:00",
                    "query": {"start": "2020-01-01", "end": self.today.isoformat()},
                    "items": [
                        {
                            "url": "https://example.org/official",
                            "title": "董事长上任",
                            "source": "测试公司",
                            "content": "我们很期待新一轮合作",
                            "published": "2022-01-01",
                        }
                    ],
                    "people": [],
                    "sources": [],
                    "pruned_count": 0,
                },
            )
        row = self.run_query()["rows"][0]
        self.assertEqual(row["metrics"]["official"], 1)
        self.assertEqual(row["metrics"]["personnel"], 1)
        self.assertEqual(row["metrics"]["positive"], 0)
        self.assertEqual(row["trend"], [0, 1, 0])

    def test_markdown_only_collection_fallback_respects_ocr_switch_and_integrity(self):
        post = self.post("文本没有命中", ocr="测试公司新品")
        post.lou = 0
        path = export_thread(ThreadRecord("nga", "7", 4, "主题", posts=[post]), self.storage)
        data = self.run_query()
        self.assertEqual(data["rows"][0]["metrics"]["unique"], 1)
        self.assertEqual(data["counts"]["markdown"], 1)
        self.assertEqual(self.run_query(include_ocr=False)["rows"][0]["metrics"]["unique"], 0)
        path.write_text("个人笔记", encoding="utf-8")
        self.assertEqual(self.run_query()["counts"]["unavailable"], 1)

    def test_export_contains_counts_only(self):
        self.thread(self.post("主机X 绝密测试正文"))
        results = self.run_query()
        files = export_result(self.root, results)
        self.assertIn("绝密测试正文", Path(files["report"]).read_text(encoding="utf8"))
        packet = read_json(files["file"])
        self.assertEqual(packet["schema"], "stock-lab/v1")
        self.assertEqual(packet["universe"], ["000001.SZ"])
        self.assertEqual(packet["signals"]["values"]["000001.SZ"]["unique"], 1)
        for sensitive in ["绝密", "主机", "example.org", "不可导出", str(self.root)]:
            self.assertNotIn(sensitive, str(packet))
        results["rows"][0]["symbol"] = ""
        self.assertIsNone(strategy(results))

    def test_invalid_watchlist(self):
        for invalid in ({"symbol": "../bad"}, {"exclude": ["测试公司"]}, {"aliases": ["X"]}):
            with self.assertRaises(ValidationError):
                Watch(name="测试公司", **invalid)
        with self.assertRaises(ValidationError):
            Query(watches=self.query.watches * 2)
        with self.assertRaises(ValidationError):
            Query(watches=self.query.watches, channels=["../outside"])

    def test_gaming_language_does_not_imply_a_change_in_management(self):
        self.thread(self.post("游戏主机X，每天上线接任务，交接任务。"))
        metrics = self.run_query()["rows"][0]["metrics"]
        self.assertEqual(metrics["personnel"], 0)
        self.assertEqual(metrics["products"], 0)

    def test_negative_and_mixed_mentions(self):
        self.assertEqual(tone("不推荐"), "negative")
        self.assertEqual(tone("好评不少，但有退货"), "mixed")
        self.assertEqual(tone("不太喜欢"), "negative")
        self.assertEqual(tone("什么情况"), "neutral")
