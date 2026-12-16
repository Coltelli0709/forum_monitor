"""将账号工作台生成的 Markdown 写入当前保存目录。"""
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from backend.core.io_utils import slugify, write_text


def save_account_report(root: Path, title: str, markdown: str) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"{timestamp}_{slugify(title, max_len=32)}_{uuid4().hex[:8]}.md"
    path = root / "reports" / "accounts" / name
    write_text(path, markdown)
    return path
