"""Browse the platform's local Markdown files using its append-only export index."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import re

from backend.core.io_utils import read_jsonl
from backend.storage.batch import ordered_reads
from backend.storage.manager import StorageManager


def _count(value):
    return value if type(value) is int and value >= 0 else 0


def _snippet(text: str, needle: str) -> str:
    """Small context around the first match in a reply or image transcription."""
    match = re.search(re.escape(needle), text, re.IGNORECASE)
    if not match:
        return ""
    first = max(0, match.start() - 36)
    last = min(len(text), match.end() + 54)
    value = " ".join(text[first:last].split())
    return ("…" if first else "") + value + ("…" if last < len(text) else "")


class ThreadLibrary:
    def __init__(self, storage: StorageManager, platform: str):
        self.platform = platform
        self.root = (storage.platform_root(platform) / "output").resolve()
        self.index = storage.output_index_path(platform)

    def path_for(self, row: dict) -> Path | None:
        # Rebuild from date/file relative to the *current* root. Never open a
        # stale absolute path from an index copied from another installation.
        try:
            path = Path(row["output_path"])
            folder = path.parent.name
            date.fromisoformat(folder)
            if not path.name.startswith(f"{row['tid']}_") or path.suffix.lower() != ".md":
                return None
            target = (self.root / folder / path.name).resolve()
            if target.is_relative_to(self.root) and target.is_file():
                return target
        except (KeyError, TypeError, ValueError, RuntimeError, OSError):
            pass
        return None

    def entries(self):
        """Most recent complete index row per id, without opening every document."""
        seen = set()
        for row in reversed(read_jsonl(self.index)):
            tid = row.get("tid")
            if row.get("summary_only") or row.get("platform", self.platform) != self.platform:
                continue
            if type(tid) is not int or not tid or tid in seen or not row.get("output_path"):
                continue
            seen.add(tid)
            yield row

    def detail(self, tid: int):
        for row in self.entries():
            if row["tid"] == tid:
                path = self.path_for(row)
                if path:
                    return path, row
                break
        # Support old collections whose index is incomplete, excluding title-only files.
        excluded = {
            Path(row["output_path"]).name
            for row in read_jsonl(self.index)
            if row.get("summary_only") and row.get("tid") == tid and isinstance(row.get("output_path"), str)
        }
        for item in sorted(self.root.glob(f"*/{tid}_*.md"), reverse=True):
            path = self.path_for({"tid": tid, "output_path": item})
            if path and path.name not in excluded:
                return path, {}
        return None, {}

    def search(self, *, query="", kind="all", since="", until="", offset=0, limit=50):
        needle = query.strip()
        results = []
        count = 0
        unreadable = 0

        def filtered():
            for row in self.entries():
                captured = str(row.get("date") or row.get("kept_at") or "")[:10]
                if (since and captured < since) or (until and captured > until):
                    continue
                if kind == "replies" and _count(row.get("posts")) < 2:
                    continue
                if kind == "ocr" and not _count(row.get("images_ocr")):
                    continue
                if kind == "updated" and not _count(row.get("updates")):
                    continue
                if kind == "real" and row.get("source_kind") == "example":
                    continue
                yield row

        folded = needle.casefold()

        def match(row):
            metadata = " ".join(str(row.get(k) or "") for k in ("tid", "subject", "author"))
            if folded in metadata.casefold():
                return row, "", None
            path = self.path_for(row)
            if path:
                try:
                    snippet = _snippet(path.read_text(encoding="utf-8"), needle)
                    return row if snippet else None, snippet, path
                except (OSError, UnicodeError):
                    pass
            return None, "", None

        rows = ordered_reads(filtered(), match) if needle else ((row, "", None) for row in filtered())
        for row, snippet, path in rows:
            if row is None:
                unreadable += int(path is None)
                continue
            if offset <= count < offset + limit:
                path = path or self.path_for(row)
                results.append(
                    {**row, "output_path": str(path or ""), "missing": not path, "snippet": snippet}
                )
            count += 1
        return {
            "platform": self.platform,
            "total": count,
            "threads": results,
            "offset": offset,
            "limit": limit,
            "unreadable": unreadable,
        }
