"""Descriptive counts only. Keep the matching text and original link for review."""

import re
from collections import Counter
from datetime import date, timedelta
from hashlib import sha256

from backend.core.io_utils import now_iso
from backend.research.query import normalize
from backend.research.sources import FORUMS, SOURCES, scan

CATEGORIES = {
    "产品进展": re.compile(r"新品|首发|发布会|正式上线|发布新|发布了|发售|量产|交付|专利|公测"),
    "资金意向": re.compile(r"投资(?!者)|扩产|融资|采购|中标|招标|合作协议|签约"),
    "人员变动": re.compile(
        r"任命|辞职|离职|卸任|换届|聘任|接任(?!务|何)|上任(?!务|何)|增补(?:董事|监事|委员)"
    ),
}
POSITIVE = ("好评", "期待", "推荐", "满意", "惊喜", "喜欢", "超预期", "值得买", "真香")
NEGATIVE = ("差评", "不满", "失望", "翻车", "退货", "避雷", "暴雷", "糟糕", "垃圾", "低于预期", "劝退")
NEGATION = re.compile(r"(?:不|没|没有|并非|别|谈不上|不是|毫无)(?:太|很|再|会|那么)?\s*$")


def tone(text):
    hits = set()
    for sign, terms in ((1, POSITIVE), (-1, NEGATIVE)):
        for term in terms:
            for match in re.finditer(term, text):
                prefix = text[max(0, match.start() - 7) : match.start()]
                hits.add(-sign if NEGATION.search(prefix) else sign)
                if len(hits) > 1:
                    return "mixed"
    if not hits:
        return "neutral"
    return "positive" if 1 in hits else "negative"


def keyword(term):
    term = normalize(term)
    bounds = term.isascii() and term.isalnum()
    return r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])" if bounds else re.escape(term)


def matcher(terms):
    return re.compile("|".join(map(keyword, sorted(terms, key=len, reverse=True)))) if terms else None


def fingerprint(text):
    # Keep price decimals, signs and dates distinct. Do not count a quote again.
    text = re.sub(r"https?://[^\s]+", " ", text)
    text = re.sub(r"[\s，。！？、,!?;；:：…“”‘’\"'~～]+", "", text)
    return sha256(text.encode("utf-8")).digest()


class Bucket:
    def __init__(self, watch, start, days):
        self.watch = watch
        self.start = start
        self.match = matcher([watch.name, *watch.aliases])
        self.exclude = matcher(watch.exclude)
        self.day_counts = [0] * days
        self.groups = {}
        self.previous = set()
        self.raw = 0
        self.excluded = 0
        self.channels = Counter()
        self.days_with_data = set()

    def add(self, e, text, context, ocr):
        match = self.match.search(text)
        via = "文字"
        if not match and ocr:
            match = self.match.search(ocr)
            via = "图片"
        if not match and self.watch.symbol and self.watch.symbol == e.symbol:
            match = re.search(re.escape(e.symbol), e.symbol)
            via = "代码"
        if not match and context:
            match = self.match.search(context)
            via = "单位"
        if not match:
            return
        if self.exclude and self.exclude.search("\n".join((text, ocr, context))):
            if e.day >= self.start:
                self.excluded += 1
            return
        body = "\n".join((text, ocr)).strip()
        key = fingerprint(body)
        if e.day < self.start:
            self.previous.add(key)
            return
        self.raw += 1
        self.channels[e.channel] += 1
        self.days_with_data.add(e.day)
        old = self.groups.get(key)
        when = e.day.isoformat()
        if old:
            old["copies"] += 1
            if old["day"] <= when:
                return
        reference = ocr if via == "图片" else text
        at = match.start() if via not in {"单位", "代码"} else 0
        left = max(0, at - 54)
        excerpt = ("…" if left else "") + " ".join(reference[left : at + 126].split())
        if len(reference) > at + 126:
            excerpt += "…"
        self.groups[key] = {
            "day": when,
            "channel": e.channel,
            "origin": e.origin,
            "title": e.title[:180],
            "url": e.url,
            "via": via,
            "word": match.group(),
            "snippet": excerpt,
            "copies": old["copies"] if old else 1,
            "tone": tone(excerpt) if e.channel in FORUMS else "official",
            "tags": [name for name, pattern in CATEGORIES.items() if pattern.search(excerpt)],
        }

    def finish(self):
        tones = Counter()
        categories = Counter()
        for row in self.groups.values():
            tones[row["tone"]] += 1
            categories.update(row["tags"])
            self.day_counts[(date.fromisoformat(row["day"]) - self.start).days] += 1
        metrics = {
            "mentions": self.raw,
            "unique": len(self.groups),
            "previous": len(self.previous),
            "change": len(self.groups) - len(self.previous),
            "active_days": len(self.days_with_data),
            "positive": tones["positive"],
            "negative": tones["negative"],
            "mixed": tones["mixed"],
            "neutral": tones["neutral"],
            "official": tones["official"],
            "products": categories["产品进展"],
            "capital": categories["资金意向"],
            "personnel": categories["人员变动"],
        }
        evidence = sorted(self.groups.values(), key=lambda item: (item["day"], item["copies"]), reverse=True)
        return {
            "name": self.watch.name,
            "symbol": self.watch.symbol,
            "metrics": metrics,
            "trend": self.day_counts,
            "sources": dict(self.channels),
            "excluded": self.excluded,
            "evidence": evidence[:100],
        }


def analyze(root, query, token):
    start = query.end - timedelta(days=query.days - 1)
    lower = start - timedelta(days=query.days)
    counts = Counter()
    buckets = [Bucket(w, start, query.days) for w in query.watches]
    for item in scan(root, query.channels, lower, query.end, token, counts):
        token.check()
        args = (
            item,
            normalize(item.text),
            normalize(item.context),
            normalize(item.ocr) if query.include_ocr else "",
        )
        for bucket in buckets:
            bucket.add(*args)
    token.check()
    rows = [bucket.finish() for bucket in buckets]
    return {
        "generated_at": now_iso(),
        "start": start.isoformat(),
        "end": query.end.isoformat(),
        "previous_start": lower.isoformat(),
        "previous_end": (start - timedelta(days=1)).isoformat(),
        "days": query.days,
        "counts": dict(counts),
        "rows": sorted(rows, key=lambda r: -r["metrics"]["unique"]),
        "channels": {k: SOURCES[k] for k in query.channels},
        "include_ocr": query.include_ocr,
        "watches": query.model_dump(mode="json")["watches"],
    }
