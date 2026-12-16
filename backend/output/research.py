"""Write a readable local report and a privacy-minimal stock simulator input."""

from datetime import datetime
from uuid import uuid4

from backend.core.io_utils import write_json, write_text


def strategy(result):
    rows = [r for r in result["rows"] if r["symbol"]]
    if not rows:
        return None
    return {
        "schema": "stock-lab/v1",
        "name": "Monitor 观察 · " + result["end"],
        "universe": [r["symbol"] for r in rows],
        "market": {"source": "tencent"},
        "filters": [{"field": "unique", "op": ">=", "value": 1}],
        "sort": [{"field": "unique", "order": "desc"}, {"field": "change", "order": "desc"}],
        "limit": min(10, len(rows)),
        "signals": {
            "generated_at": result["generated_at"],
            "start": result["start"],
            "end": result["end"],
            "values": {r["symbol"]: r["metrics"] for r in rows},
        },
    }


def one_line(value):
    return " ".join(str(value).split()).replace("|", "｜")


def report(result):
    lines = [
        "# 研究看板",
        "",
        result["start"] + " 至 " + result["end"] + " · 生成于 " + result["generated_at"],
        "",
        "对照期 " + result["previous_start"] + " 至 " + result["previous_end"],
        "来源 " + "、".join(result["channels"].values()) + (" · 含图片文字" if result["include_ocr"] else ""),
        "",
        "按本地获取日期归组。每层或每篇命中计一次，同一时段内归并相同文案。语气和事件仅为词语线索。",
        "",
        "| 对象 | 代码 | 命中 | 去重 | 上期 | 增减 | 正向 | 负向 | 产品 | 资金 | 人事 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in result["rows"]:
        m = row["metrics"]
        fields = [row["name"], row["symbol"]] + [
            m[k]
            for k in (
                "mentions",
                "unique",
                "previous",
                "change",
                "positive",
                "negative",
                "products",
                "capital",
                "personnel",
            )
        ]
        lines.append("| " + " | ".join(map(one_line, fields)) + " |")
    lines += ["", "## 匹配条件", ""]
    for watch in result["watches"]:
        lines.append(
            "- "
            + one_line("、".join([watch["name"], *watch["aliases"]]))
            + " · 排除 "
            + one_line("、".join(watch["exclude"]) or "无")
        )
    for row in result["rows"]:
        lines += ["", "## " + one_line(row["name"]) + " · 最近最多 100 条去重证据", ""]
        if not row["evidence"]:
            lines.append("本期无命中。")
        for item in row["evidence"]:
            lines += [
                "- "
                + one_line(
                    " · ".join(
                        [
                            item["day"],
                            result["channels"][item["channel"]],
                            item["origin"],
                            item["title"],
                            str(item["copies"]) + " 次",
                        ]
                    )
                ),
                "  " + one_line(item["snippet"]),
                "  " + one_line(item["url"]),
                "",
            ]
    return "\n".join(lines).rstrip() + "\n"


def export_result(root, result):
    name = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8]
    folder = root / "reports" / "research"
    md = folder / (name + ".md")
    js = folder / (name + ".json")
    write_text(md, report(result))
    body = strategy(result)
    if body:
        write_json(js, body)
    return {"report": str(md), "file": str(js) if body else "", "strategy": body}
