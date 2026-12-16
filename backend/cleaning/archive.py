"""Capture what was already available when an item was pruned."""

from hashlib import sha256
from pathlib import Path
from urllib.parse import unquote

from backend.core.io_utils import now_iso, read_json, read_jsonl, write_json, write_text
from backend.cleaning.exceptions import KeepList, PLATFORMS
from backend.storage.manager import StorageManager

MODES = ("topics", "accounts", "funds", "people")


def _source_folder(source: str) -> str:
    return "source-" + "".join(
        f"%{ord(char):02X}" if char in '%<>:"/\\|?*. ' or ord(char) < 32 else char for char in source
    )


def _searchable(record):
    fields = ("title", "url", "reason", "stage", "recorded_at")
    text = " ".join(str(record.get(key) or "") for key in fields)
    return (text + " " + _captured_text(record.get("captured") or {})).casefold()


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

    def save(
        self,
        mode: str,
        source: str,
        title: str,
        url: str,
        *,
        reason: str,
        stage: str,
        captured: dict | None = None,
        key: str = "",
    ) -> None:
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

    def list(
        self, mode: str, source: str | None = None, limit: int = 100, *, offset=0, query="", only_keep=False
    ) -> tuple[list[dict], int]:
        modes = (mode,) if mode in MODES else MODES
        files = []
        keep = KeepList(self.root.parent).load()
        for scope in modes:
            for file in (self.root / scope).glob("source-*/*.json"):
                label = unquote(file.parent.name.removeprefix("source-"))
                if source is not None and source != label:
                    continue
                key = label + "/" + file.stem
                allowed = scope == "topics" and label in PLATFORMS
                if only_keep and (not allowed or key not in keep):
                    continue
                try:
                    files.append((file.stat().st_mtime_ns, file, label, allowed))
                except OSError:
                    continue
        files.sort(key=lambda entry: entry[0], reverse=True)
        needle = query.strip().casefold()
        rows = []
        count = 0
        for _, file, label, allowed in files:
            visible = offset <= count < offset + limit
            if not needle and not visible:
                count += 1
                continue
            record = read_json(file)
            if not isinstance(record, dict):
                continue
            body_offset = record.pop("body_start", None)
            if isinstance(body_offset, int) and body_offset >= 0:
                try:
                    text = file.with_suffix(".md").read_text(encoding="utf-8")
                    record["captured"] = {"content": text[body_offset:].strip()}
                except (OSError, UnicodeError):
                    pass
            if needle and needle not in (label.casefold() + " " + _searchable(record)):
                continue
            if visible:
                if allowed:
                    record["key"] = file.stem
                    record["keep"] = label + "/" + file.stem in keep
                rows.append({**record, "mode": file.parent.parent.name, "source": label})
            count += 1

        legacy = []
        if "topics" in modes and not only_keep:
            storage = StorageManager(self.root.parent)
            for platform in PLATFORMS:
                if source is not None and source != platform:
                    continue
                seen = set()
                for row in reversed(read_jsonl(storage.skipped_log_path(platform))):
                    tid = row.get("tid")
                    if tid in seen:
                        continue
                    seen.add(tid)
                    digest = sha256(str(tid).encode()).hexdigest()
                    if (self.root / "topics" / ("source-" + platform) / f"{digest}.json").exists():
                        continue
                    old = {
                        "mode": "topics",
                        "source": platform,
                        "title": row.get("subject", ""),
                        "url": row.get("url", ""),
                        "reason": row.get("reason", ""),
                        "stage": row.get("stage", ""),
                        "recorded_at": row.get("ts", ""),
                    }
                    if needle and needle not in _searchable(old):
                        continue
                    legacy.append(old)
        legacy.sort(key=lambda row: row["recorded_at"], reverse=True)
        remaining = limit - len(rows)
        first = max(0, offset - count)
        return rows + legacy[first : first + remaining], count + len(legacy)
