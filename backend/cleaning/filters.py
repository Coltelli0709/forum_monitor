"""清洗脚本：关键词过滤器（八卦/情感题材直接 skip）。"""
from __future__ import annotations


def normalize_text(text: str) -> str:
    return (text or "").lower()


class KeywordFilter:
    """子串匹配的关键词过滤器（大小写不敏感）。"""

    def __init__(self, keywords: list[str] | None = None):
        self.keywords = list(dict.fromkeys(k.strip().lower() for k in (keywords or []) if isinstance(k, str) and k.strip()))

    def matches(self, text: str) -> list[str]:
        haystack = normalize_text(text)
        return [keyword for keyword in self.keywords if keyword in haystack]

    def match(self, text: str) -> str:
        """返回命中的第一个关键词；未命中返回空字符串。"""
        haystack = normalize_text(text)
        if not haystack:
            return ""
        for keyword in self.keywords:
            if keyword in haystack:
                return keyword
        return ""
