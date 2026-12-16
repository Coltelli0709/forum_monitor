"""Recover floors from unchanged, indexed Markdown when intermediate OCR files are absent."""

from hashlib import sha256
import re

from backend.core.models import ImageRef, Post, ThreadRecord

FLOOR = re.compile(r"^## (\d+)楼 · [^\n]*$", re.M)
STAMP = re.compile(r"^_\d{4}-\d{2}-\d{2} \d\d:\d\d_\s*")


def recover(path, row, platform):
    if not row.get("sha256") or row.get("source_kind") == "example" or row.get("summary_only"):
        return None
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != row["sha256"]:
        return None
    parts = FLOOR.split(raw.decode("utf-8"))
    if len(parts) != row.get("posts", 0) * 2 + 1:
        return None
    marker = "**" + row.get("ocr_heading", "图片提取文字：") + "**\n\n"
    posts = []
    for index in range(1, len(parts), 2):
        body = STAMP.sub("", parts[index + 1].strip())
        content, *images = body.split(marker)
        posts.append(
            Post(
                lou=int(parts[index]),
                content=content.strip(),
                images=[ImageRef(ocr_text=image.strip()) for image in images if image.strip()],
            )
        )
    return ThreadRecord(platform, "", row["tid"], row.get("subject", ""), url=row.get("url", ""), posts=posts)
