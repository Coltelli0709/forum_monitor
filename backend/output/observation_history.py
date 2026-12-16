"""Keep prior offset indexes. A run's Markdown is its only copy of the body."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import re

from backend.core.io_utils import read_json, write_json

ID = re.compile(r"[a-f0-9]{12}")


def valid(index):
    return (
        isinstance(index, dict)
        and index.get("format") == "markdown"
        and ID.fullmatch(str(index.get("id", "")))
        and isinstance(index.get("query"), dict)
        and isinstance(index.get("items"), list)
    )


def archive_latest(folder: Path):
    previous = read_json(folder / "latest.json")
    if valid(previous):
        target = folder / "history" / (previous["id"] + ".json")
        if not target.exists():
            write_json(target, previous)


def indexes(folder: Path):
    latest = read_json(folder / "latest.json")
    newest = None
    if valid(latest):
        newest = latest["id"]
        yield latest
    files = (folder / "history").glob("*.json")
    for path in sorted(files, key=lambda p: p.stat().st_mtime_ns, reverse=True):
        if path.stem == newest or not ID.fullmatch(path.stem):
            continue
        index = read_json(path)
        if valid(index) and index["id"] == path.stem:
            yield index


def list_runs(folder: Path, limit=50):
    result = []
    for index in indexes(folder):
        query = index["query"]
        label = query.get("company") or query.get("name") or query.get("industry")
        if not label and (query.get("organizations") or query.get("filings")):
            names = [source["name"] for source in index.get("sources", []) if source.get("name")]
            label = "、".join(names[:2]) + (f" 等 {len(names)} 家" if len(names) > 2 else "")
        result.append(
            {
                "id": index["id"],
                "completed_at": index.get("completed_at", ""),
                "count": len(index["items"]),
                "label": label or "观察记录",
                "start": query.get("start"),
                "end": query.get("end"),
            }
        )
        if len(result) >= limit:
            break
    return result


def load_run(folder: Path, identifier: str | None = None):
    if identifier is not None and not ID.fullmatch(identifier):
        return None
    index = read_json(folder / "latest.json")
    if identifier and (not valid(index) or identifier != index["id"]):
        index = read_json(folder / "history" / (identifier + ".json"))
    if not valid(index) or (identifier and index["id"] != identifier):
        return None
    path = folder / "runs" / (index["id"] + ".md")
    index["path"] = str(path)
    try:
        text = path.read_text(encoding="utf-8")
        expected = index.get("sha256")
        if expected and sha256(text.encode("utf-8")).hexdigest() != expected:
            text = ""
            index["notice"] = "Markdown 已在程序外修改。原文件保留，请在文件中查看正文。"
    except (OSError, UnicodeError):
        text = ""
        index["notice"] = "未能读取原 Markdown 文件，当前仅显示索引中的标题和来源。"
    for row in index["items"]:
        start, end = row.pop("body_range", (0, 0))
        row["content"] = text[start:end]
    return index


def _scope(query):
    return {
        key: sorted(value) if isinstance(value, list) else value
        for key, value in query.items()
        if key not in {"start", "end"}
        and (query.get("filings") or key not in {"filings", "filing_keywords", "filing_limit"})
    }


def _key(article):
    return tuple(article.get(field, "") for field in ("source", "url", "person", "company"))


def _body(article):
    text = " ".join((article.get("content") or "").split())
    return sha256(text.encode("utf-8")).hexdigest() if text else ""


def compare(folder: Path, result: dict):
    """Compare observed items, never infer a deletion or a website publication date."""
    target = _scope(result["query"])
    for index in indexes(folder):
        if _scope(index["query"]) != target or index["id"] == result["id"]:
            continue
        if any(s.get("status") in {"error", "partial"} for s in index.get("sources", [])):
            continue
        prior = load_run(folder, index["id"])
        if not prior or prior.get("notice"):
            continue
        old = {_key(row): _body(row) for row in prior["items"]}
        items = []
        new_count = changed_count = 0
        for row in result["items"]:
            key = _key(row)
            status = ""
            if key not in old:
                new_count += 1
                status = "new"
            elif old[key] and (body := _body(row)) and old[key] != body:
                changed_count += 1
                status = "changed"
            items.append({**row, "change": status})
        return {
            **result,
            "items": items,
            "comparison": {
                "id": prior["id"],
                "completed_at": prior.get("completed_at", ""),
                "start": prior["query"]["start"],
                "end": prior["query"]["end"],
                "new": new_count,
                "changed": changed_count,
            },
        }
    return result
