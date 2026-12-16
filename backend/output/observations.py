"""Markdown is the result. The small JSON index keeps UI fields and body offsets."""
from pathlib import Path
from hashlib import sha256

from backend.core.io_utils import write_json, write_text
from backend.output.observation_history import archive_latest, compare, load_run

LABELS = {"funds": "大型集体资金意向观察", "people": "人员观察"}


def heading(value: str) -> str:
    return " ".join(value.split())


def persist_observation(folder: Path, mode: str, result: dict) -> dict:
    path = folder / "runs" / (result["id"] + ".md")
    result = compare(folder, result)
    date_range = result["query"]
    text = (f"# {LABELS[mode]}\n\n{date_range['start']} 至 {date_range['end']}\n\n"
            f"采集 {len(result['items'])} 条，剪枝 {result['pruned_count']} 条。\n\n")
    if baseline := result.get("comparison"):
        text += (f"对照上次相同筛选（{baseline['start']} 至 {baseline['end']}），"
                 f"本次多出 {baseline['new']} 条，正文有变化 {baseline['changed']} 条。"
                 "日期范围和网页可见性会影响对比。\n\n")
    if result["people"]:
        text += "## 人员候选\n\n"
        for person in result["people"]:
            info = " · ".join(filter(None, (person["name"], person["role"], person["company"], person["evidence"])))
            text += "- " + heading(info) + (" · " + person["url"] if person["url"] else "") + "\n"
        text += "\n"
    rows = []
    for article in result["items"]:
        change = {"new": "本次多出", "changed": "正文有变化"}.get(article.get("change"))
        details = " · ".join(filter(None, (change, article["published"], article["source"], article.get("person"),
                                          "、".join(article.get("tags", [])))))
        text += f"## {heading(article['title'])}\n\n{details}\n\n{article['url']}\n\n"
        body = article.get("content", "").strip()
        rows.append({**{key: value for key, value in article.items() if key != "content"},
                     "body_range": [len(text), len(text) + len(body)]})
        text += body + "\n\n"
    failures = [source for source in result["sources"] if source["status"] != "ok"]
    if failures:
        text += "## 来源状态\n\n" + "".join(f"- {heading(row['name'])} · {heading(row['message'])}\n" for row in failures)
    markdown = text.rstrip() + "\n"
    archive_latest(folder)
    write_text(path, markdown)
    index = {**result, "path": str(path), "items": rows, "format": "markdown",
             "sha256": sha256(markdown.encode("utf-8")).hexdigest()}
    write_json(folder / "latest.json", index)
    return {**result, "path": str(path)}


def latest_observation(folder: Path) -> dict | None:
    return load_run(folder)
