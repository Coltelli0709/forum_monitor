"""无需站点会话的来源，以及可重复运行的本地示例数据。"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from backend.core.io_utils import now_iso
from backend.core.models import Post, ThreadRecord, ThreadSummary
from backend.platforms.base import LoginStatus, PlatformAdapter


class GuestAdapter(PlatformAdapter):
    access_message = "访客网页采集"

    def requires_login(self, settings: dict) -> bool:
        return False

    def login_status(self) -> LoginStatus:
        return LoginStatus(platform=self.name, state="guest", message=self.access_message)

    def start_login(self) -> LoginStatus:
        return self.login_status()

    def logout(self) -> LoginStatus:
        return self.login_status()

    def fetch_image(self, url: str, dest_path: Path, timeout: float = 20.0) -> bool:
        return False


@dataclass(frozen=True)
class ExampleTopic:
    title: str
    body: str
    reply: str
    kind: str = ""


class ExampleFeed:
    def __init__(self, platform: str, topics: tuple[ExampleTopic, ...]):
        self.platform = platform
        self.topics = topics

    def list(self, source: str, limit: int, kind: str = "") -> list[ThreadSummary]:
        key = int.from_bytes(sha256(source.encode("utf-8")).digest()[:5], "big")
        return [
            ThreadSummary(
                platform=self.platform, fid=source, tid=-(key * 1000 + index + 1),
                subject=f"{source} · {topic.title}", author="示例作者", replies=1,
            )
            for index, topic in enumerate(self.topics) if not kind or topic.kind == kind
        ][:limit]

    def detail(self, summary: ThreadSummary) -> ThreadRecord:
        topic = self.topics[abs(summary.tid) % 1000 - 1]
        return ThreadRecord(
            platform=self.platform, fid=summary.fid, tid=summary.tid, subject=summary.subject,
            author=summary.author, crawled_at=now_iso(), source_kind="example",
            posts=[Post(lou=0, author="示例作者", content=topic.body), Post(lou=1, author="示例读者", content=topic.reply)],
        )


class ExampleAdapter(GuestAdapter):
    access_message = "本地示例数据"
    feed: ExampleFeed

    def example_query(self) -> tuple[str, str]:
        raise NotImplementedError

    def list_threads(self, limit: int = 30) -> list[ThreadSummary]:
        source, kind = self.example_query()
        return self.feed.list(source, limit, kind)

    def fetch_thread(self, summary: ThreadSummary, max_posts: int = 200, max_pages: int = 50) -> ThreadRecord:
        return self.feed.detail(summary)
