"""Markdown is the result. The small JSON index keeps UI fields and body offsets."""
from pathlib import Path
import re

from backend.core.io_utils import read_json, write_json, write_text

LABELS = {"funds": "大型集体资金意向观察", "people": "人员观察"}


def heading(value: str) -> str:
    return " ".join(value.split())


def persist_observation(folder: Path, mode: str, result: dict) -> dict:
    path = folder / "runs" / (result["id"] + ".md")
    date_range = result["query"]
    text = (f"# {LABELS[mode]}\n\n{date_range['start']} 至 {date_range['end']}\n\n"
            f"采集 {len(result['items'])} 条，剪枝 {result['pruned_count']} 条。\n\n")
    if result["people"]:
        text += "## 人员候选\n\n"
        for person in result["people"]:
            info = " · ".join(filter(None, (person["name"], person["role"], person["company"], person["evidence"])))
            text += "- " + heading(info) + (" · " + person["url"] if person["url"] else "") + "\n"
        text += "\n"
    rows = []
    for article in result["items"]:
        details = " · ".join(filter(None, (article["published"], article["source"], article.get("person"),
                                          "、".join(article.get("tags", [])))))
        text += f"## {heading(article['title'])}\n\n{details}\n\n{article['url']}\n\n"
        body = article.get("content", "").strip()
        rows.append({**{key: value for key, value in article.items() if key != "content"},
                     "body_range": [len(text), len(text) + len(body)]})
        text += body + "\n\n"
    failures = [source for source in result["sources"] if source["status"] != "ok"]
    if failures:
        text += "## 来源状态\n\n" + "".join(f"- {heading(row['name'])} · {heading(row['message'])}\n" for row in failures)
    write_text(path, text.rstrip() + "\n")
    write_json(folder / "latest.json", {**result, "path": str(path), "items": rows, "format": "markdown"})
    return {**result, "path": str(path)}


def latest_observation(folder: Path) -> dict | None:
    result = read_json(folder / "latest.json")
    if not result or result.get("format") != "markdown":
        return result
    identifier = str(result.get("id", ""))
    if not re.fullmatch(r"[a-f0-9]{12}", identifier):
        return None
    path = folder / "runs" / (identifier + ".md")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        text = ""
    for row in result["items"]:
        start, end = row.pop("body_range", (0, 0))
        row["content"] = text[start:end]
    return result
