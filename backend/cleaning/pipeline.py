"""只有标题与楼主正文的不同关键词命中数达到阈值时才剪枝。"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from backend.core.bbcode import strip_bbcode
from backend.cleaning.filters import KeywordFilter


@dataclass
class Decision:
    keep: bool = True
    stage: str = ""
    keyword: str = ""
    reason: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class CleaningPipeline:
    def __init__(self, settings: dict):
        filters_cfg = settings.get("filters") or {}
        self.enabled = bool(filters_cfg.get("enabled", True))
        self.keyword_filter = KeywordFilter(filters_cfg.get("skip_keywords") or [])
        self.threshold = int(filters_cfg.get("min_keyword_hits", 3))
        self.rules = {"min_keyword_hits": self.threshold, "keywords": self.keyword_filter.keywords}

    def check_text(self, text: str, stage: str) -> Decision:
        if not self.enabled:
            return Decision()
        matches = self.keyword_filter.matches(text)
        if len(matches) < self.threshold:
            return Decision()
        return Decision(
            keep=False, stage=stage, keyword="、".join(matches),
            reason=f"命中 {len(matches)} 个不同剪枝词，达到阈值 {self.threshold}",
        )

    def pre_filter(self, summary) -> Decision:
        return self.check_text(strip_bbcode(summary.subject), "pre_filter")

    def filter_record(self, record) -> Decision:
        topic = next((post for post in record.posts if post.lou == 0), None)
        if topic is None and record.posts and record.posts[0].lou < 0:
            topic = record.posts[0]
        content = strip_bbcode(topic.content) if topic else ""
        return self.check_text(strip_bbcode(record.subject) + "\n" + content, "filter_record")
