"""平台无关的数据模型：帖子摘要 / 帖子记录 / 图片引用。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


@dataclass
class ImageRef:
    url: str = ""
    local_path: str = ""
    ocr_text: str = ""

    def to_dict(self) -> dict:
        return {
            "url": self.url,
            "local_path": self.local_path,
            "ocr_text": self.ocr_text,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "ImageRef":
        data = data if isinstance(data, dict) else {}
        return cls(
            url=str(data.get("url") or ""),
            local_path=str(data.get("local_path") or ""),
            ocr_text=str(data.get("ocr_text") or ""),
        )


@dataclass
class Post:
    pid: int = 0
    lou: int = -1
    author: str = ""
    authorid: str = ""
    postdate: int = 0
    content: str = ""
    images: list[ImageRef] = field(default_factory=list)
    captured_at: str = ""

    def to_dict(self) -> dict:
        return {
            "pid": self.pid,
            "lou": self.lou,
            "author": self.author,
            "authorid": self.authorid,
            "postdate": self.postdate,
            "content": self.content,
            "images": [img.to_dict() for img in self.images],
            "captured_at": self.captured_at,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "Post":
        data = data if isinstance(data, dict) else {}
        lou = data.get("lou")
        return cls(
            pid=_as_int(data.get("pid"), 0),
            lou=_as_int(lou, -1) if lou is not None else -1,
            author=str(data.get("author") or ""),
            authorid=str(data.get("authorid") or ""),
            postdate=_as_int(data.get("postdate"), 0),
            content=str(data.get("content") or ""),
            captured_at=str(data.get("captured_at") or ""),
            images=[ImageRef.from_dict(x) for x in (data.get("images") or []) if isinstance(x, dict)],
        )


@dataclass
class ThreadSummary:
    platform: str
    fid: str
    tid: int
    subject: str
    author: str = ""
    postdate: int = 0
    replies: int = 0
    url: str = ""
    summary_only: bool = False

    def to_dict(self) -> dict:
        return {
            "platform": self.platform,
            "fid": self.fid,
            "tid": self.tid,
            "subject": self.subject,
            "author": self.author,
            "postdate": self.postdate,
            "replies": self.replies,
            "url": self.url,
            "summary_only": self.summary_only,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "ThreadSummary":
        data = data if isinstance(data, dict) else {}
        return cls(
            platform=str(data.get("platform") or ""),
            fid=str(data.get("fid") or ""),
            tid=_as_int(data.get("tid"), 0),
            subject=str(data.get("subject") or ""),
            author=str(data.get("author") or ""),
            postdate=_as_int(data.get("postdate"), 0),
            replies=_as_int(data.get("replies"), 0),
            url=str(data.get("url") or ""),
            summary_only=data.get("summary_only") is True,
        )


@dataclass
class ThreadRecord:
    platform: str
    fid: str
    tid: int
    subject: str
    author: str = ""
    postdate: int = 0
    url: str = ""
    crawled_at: str = ""
    posts: list[Post] = field(default_factory=list)
    summary_only: bool = False
    source_kind: str = "public"
    prune_reason: str = ""

    def to_dict(self) -> dict:
        return {
            "platform": self.platform,
            "fid": self.fid,
            "tid": self.tid,
            "subject": self.subject,
            "author": self.author,
            "postdate": self.postdate,
            "url": self.url,
            "crawled_at": self.crawled_at,
            "posts": [post.to_dict() for post in self.posts],
            "summary_only": self.summary_only,
            "source_kind": self.source_kind,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "ThreadRecord":
        data = data if isinstance(data, dict) else {}
        return cls(
            platform=str(data.get("platform") or ""),
            fid=str(data.get("fid") or ""),
            tid=_as_int(data.get("tid"), 0),
            subject=str(data.get("subject") or ""),
            author=str(data.get("author") or ""),
            postdate=_as_int(data.get("postdate"), 0),
            url=str(data.get("url") or ""),
            crawled_at=str(data.get("crawled_at") or ""),
            posts=[Post.from_dict(x) for x in (data.get("posts") or []) if isinstance(x, dict)],
            summary_only=data.get("summary_only") is True,
            source_kind=str(data.get("source_kind") or "public"),
        )
