"""User-controlled keyword exceptions, scoped to one library and forum identity."""

from hashlib import sha256
from pathlib import Path
from threading import Lock
import re

from backend.core.io_utils import read_json, write_json

_lock = Lock()
PLATFORMS = ("nga", "tieba", "xiaohongshu", "qzone")


def identity(key):
    return sha256(str(key).encode("utf-8")).hexdigest()


class KeepList:
    def __init__(self, root: Path):
        self.path = root / "pruned" / "keep.json"

    def load(self):
        values = read_json(self.path, [])
        return {item for item in values if isinstance(item, str)} if isinstance(values, list) else set()

    def set(self, platform, digest, keep):
        if platform not in PLATFORMS or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("请选择已有话题剪枝记录")
        entry = platform + "/" + digest
        with _lock:
            values = self.load()
            if keep:
                file = self.path.parent / "topics" / ("source-" + platform) / (digest + ".json")
                if not file.is_file():
                    raise ValueError("记录未找到，保存目录可能已切换")
                values.add(entry)
            else:
                values.discard(entry)
            write_json(self.path, sorted(values))
        return keep
