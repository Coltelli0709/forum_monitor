"""通用文件读写工具：原子写 JSON / 文本、JSONL 追加读取、时间与 slug 工具。"""
from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Optional


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def write_json(path: Path | str, data: Any) -> None:
    """原子写入 JSON（先写临时文件再 os.replace，避免半截文件）。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def read_json(path: Path | str, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        return default
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def write_text(path: Path | str, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def append_jsonl(path: Path | str, obj: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False) + "\n")


def read_jsonl(path: Path | str, limit: Optional[int] = None) -> list[dict]:
    """读取 JSONL，损坏的行直接跳过；limit 取最后 N 行（按文件顺序）。"""
    path = Path(path)
    if not path.exists():
        return []
    rows: list[dict] = []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if isinstance(item, dict):
                    rows.append(item)
    except OSError:
        return []
    if limit is not None and limit >= 0:
        return rows[-limit:] if limit else []
    return rows


def iter_lines(text: str) -> Iterable[str]:
    for line in (text or "").splitlines():
        yield line


def slugify(text: str, max_len: int = 48) -> str:
    """生成文件名安全的 slug：保留中文与字母数字，其余折叠为下划线。"""
    text = re.sub(r"\[[^\]]*\]", " ", text or "")
    text = re.sub(r"[^\w一-鿿]+", "_", text, flags=re.UNICODE)
    text = re.sub(r"_+", "_", text).strip("_")
    return text[:max_len].rstrip("_") or "untitled"
