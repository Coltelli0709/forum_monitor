"""Capture what was already available when an item was pruned."""
from hashlib import sha256
from pathlib import Path
from urllib.parse import unquote

from backend.core.io_utils import now_iso, read_json, read_jsonl, write_json, write_text
from backend.storage.manager import StorageManager

MODES = ("topics", "accounts", "funds", "people")


def _source_folder(source: str) -> str:
    return "source-" + "".join(f"%{ord(char):02X}" if char in '%<>:"/\\|?*. ' or ord(char) < 32 else char
                               for char in source)


def _captured_text(record: dict) -> str:
    if record.get("content"):
        return str(record["content"])
    if record.get("posts"):
        parts = []
        for post in record["posts"]:
            images = [image.get("ocr_text") or image.get("url") for image in post.get("images", [])]
            parts.append("\n".join(filter(None, (post.get("author"), post.get("content"), *images))))
        return "\n\n".join(parts)
    fields = ("published", "person", "company", "handle", "count", "replies", "author")
    return "\n".join(str(record[field]) for field in fields if record.get(field))


class PrunedArchive:
    def __init__(self, root: Path, settings: dict | None = None):
        self.root = root / "pruned"
        self.title_link_only = (settings or {}).get("filters", {}).get("pruned_title_link_only") is True

    def save(self, mode: str, source: str, title: str, url: str, *,
             reason: str, stage: str, captured: dict | None = None, key: str = "") -> None:
        if mode not in MODES:
            raise ValueError("未知剪枝模式")
        folder = self.root / mode / _source_folder(source)
        identity = sha256((key or url or title).encode()).hexdigest()
        record = {"title": title, "url": url}
        markdown = "# " + " ".join(title.split()) + "\n\n" + url + "\n"
        if not self.title_link_only:
            record.update(reason=reason, stage=stage, recorded_at=now_iso())
            markdown += "\n" + reason + "\n"
            body = _captured_text(captured or {})
            if body:
                markdown += "\n## 已取得的内容\n\n"
                record["body_start"] = len(markdown)
                markdown += body.rstrip() + "\n"
        write_text(folder / f"{identity}.md", markdown)
        write_json(folder / f"{identity}.json", record)

    def list(self, mode: str, source: str | None = None, limit: int = 100) -> tuple[list[dict], int]:
        modes = (mode,) if mode in MODES else MODES
        files = []
        for scope in modes:
            for file in (self.root / scope).glob("source-*/*.json"):
                label = unquote(file.parent.name.removeprefix("source-"))
                if source is not None and source != label:
                    continue
                try:
                    files.append((file.stat().st_mtime, file, label))
                except FileNotFoundError:
                    continue
        recent = sorted(files, key=lambda entry: entry[0], reverse=True)
        rows = []
        for _, file, label in recent[:limit]:
            record = read_json(file)
            if isinstance(record, dict):
                offset = record.pop("body_start", None)
                if isinstance(offset, int):
                    try:
                        main = file.with_suffix(".md").read_text(encoding="utf-8")
                        record["captured"] = {"content": main[offset:].strip()}
                    except OSError:
                        pass
                rows.append({**record, "mode": file.parent.parent.name, "source": label})

        legacy = []
        if "topics" in modes:
            storage = StorageManager(self.root.parent)
            platforms = ("nga", "tieba", "xiaohongshu", "qzone")
            for platform in platforms:
                if source is not None and source != platform:
                    continue
                seen = set()
                for row in reversed(read_jsonl(storage.skipped_log_path(platform))):
                    tid = row.get("tid")
                    if tid in seen:
                        continue
                    seen.add(tid)
                    identity = sha256(str(tid).encode()).hexdigest()
                    if (self.root / "topics" / ("source-" + platform) / f"{identity}.json").exists():
                        continue
                    legacy.append({
                        "mode": "topics", "source": platform, "title": row.get("subject", ""),
                        "url": row.get("url", ""), "reason": row.get("reason", ""),
                        "stage": row.get("stage", ""), "recorded_at": row.get("ts", ""),
                    })
        legacy.sort(key=lambda row: row["recorded_at"], reverse=True)
        return (rows + legacy)[:limit], len(recent) + len(legacy)
