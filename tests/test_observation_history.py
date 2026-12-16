"""Offline checks for the observation archive and cross-run comparison."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.output.observation_history import list_runs, load_run
from backend.output.observations import persist_observation


class ObservationHistoryTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def record(self, number, bodies, units=("a", "b"), status="ok"):
        result = {
            "id": f"{number:012x}",
            "completed_at": f"2026-12-{number:02d}T16:00:00",
            "query": {
                "start": "2026-11-01",
                "end": f"2026-12-{number:02d}",
                "organizations": list(units),
                "signals_only": False,
            },
            "sources": [{"name": "单位", "status": status, "message": ""}],
            "pruned_count": 0,
            "people": [],
            "items": [
                {
                    "source": "单位",
                    "url": f"https://example.org/{i}",
                    "published": "2026-11-10",
                    "title": "公告",
                    "content": text,
                }
                for i, text in enumerate(bodies)
            ],
        }
        return persist_observation(self.folder, "funds", result)

    def test_comparison_uses_same_selection_ignoring_date_and_order(self):
        first = self.record(1, ["第一行\n第二行", "原先"])
        self.record(2, ["其他"], units=("c",))
        self.record(3, [], status="error")
        result = self.record(4, ["第一行  第二行", "改动", "多出"], units=("b", "a"))
        self.assertEqual([item["change"] for item in result["items"]], ["", "changed", "new"])
        self.assertEqual(result["comparison"]["id"], first["id"])
        self.assertEqual(load_run(self.folder)["items"], result["items"])
        self.assertEqual(load_run(self.folder, first["id"])["items"], first["items"])
        self.assertEqual(list_runs(self.folder, 2)[0]["id"], result["id"])
        self.assertEqual(len(list_runs(self.folder)), 4)
        self.assertIn("正文有变化 1 条", Path(result["path"]).read_text(encoding="utf-8"))
        self.assertNotIn("第一行", (self.folder / "latest.json").read_text(encoding="utf-8"))

    def test_user_edits_are_safe_and_missing_document_excluded_from_comparison(self):
        first = self.record(1, ["原始正文"])
        path = Path(first["path"])
        path.write_text("自己的修改", encoding="utf-8")
        self.assertIn("修改", load_run(self.folder)["notice"])
        self.assertEqual(load_run(self.folder)["items"][0]["content"], "")
        self.assertNotIn("comparison", self.record(2, ["其他正文"]))
        self.assertEqual(path.read_text(encoding="utf-8"), "自己的修改")
        path.rename(path.with_suffix(".bak"))
        self.assertIn("未能读取", load_run(self.folder, first["id"])["notice"])

    def test_moved_collection_and_invalid_id(self):
        first = self.record(1, ["历史正文"])
        self.record(2, ["第二次"])
        moved = self.folder / "moved"
        moved.mkdir()
        for name in ("history", "runs", "latest.json"):
            (self.folder / name).rename(moved / name)
        self.assertIsNone(load_run(moved, "../latest"))
        prior = load_run(moved, first["id"])
        self.assertTrue(Path(prior["path"]).is_relative_to(moved))
        self.assertEqual(prior["items"][0]["content"], "历史正文")
