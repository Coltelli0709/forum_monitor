"""storage 目录约定：

<storage_root>/
└── <platform>/                # 一级：按平台分二级文件夹（nga / xiaohongshu / ...）
    ├── raw/                   # 原始数据（爬取后未加工）
    │   ├── threads/<tid>.json
    │   ├── images/<tid>/...
    │   └── skipped.jsonl      # 剪枝（skip）日志
    ├── cleaned/               # 工序 1：清洗/过滤后
    │   └── threads/<tid>.json
    ├── ocr/                   # 工序 2：图片 OCR 后
    │   └── threads/<tid>.json
    ├── output/                # 工序 3：最终输出
    │   ├── <YYYY-MM-DD>/<tid>_<slug>.md
    │   └── index.jsonl
    └── state.json             # 该平台的爬取进度（已见 tid 等）
"""
from __future__ import annotations

from pathlib import Path

STAGES = ("raw", "cleaned", "ocr", "output")


class StorageManager:
    def __init__(self, root: Path | str):
        self.root = Path(root).expanduser()

    # ---------- 基础路径 ----------
    def platform_root(self, platform: str) -> Path:
        return self.root / platform

    def ensure_layout(self, platform: str) -> None:
        base = self.platform_root(platform)
        for stage in STAGES:
            (base / stage).mkdir(parents=True, exist_ok=True)
        for sub in (
            ("raw", "threads"),
            ("raw", "images"),
            ("cleaned", "threads"),
            ("ocr", "threads"),
        ):
            (base.joinpath(*sub)).mkdir(parents=True, exist_ok=True)

    # ---------- 各工序数据文件 ----------
    def _threads_path(self, platform: str, stage: str, tid: int) -> Path:
        folder = self.platform_root(platform) / stage / "threads"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{tid}.json"

    def raw_thread_path(self, platform: str, tid: int) -> Path:
        return self._threads_path(platform, "raw", tid)

    def cleaned_thread_path(self, platform: str, tid: int) -> Path:
        return self._threads_path(platform, "cleaned", tid)

    def ocr_thread_path(self, platform: str, tid: int) -> Path:
        return self._threads_path(platform, "ocr", tid)

    def raw_image_dir(self, platform: str, tid: int) -> Path:
        folder = self.platform_root(platform) / "raw" / "images" / str(tid)
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    # ---------- 输出 ----------
    def output_dir(self, platform: str, date_str: str) -> Path:
        folder = self.platform_root(platform) / "output" / date_str
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def output_index_path(self, platform: str) -> Path:
        return self.platform_root(platform) / "output" / "index.jsonl"

    # ---------- 日志与进度 ----------
    def state_path(self, platform: str) -> Path:
        return self.platform_root(platform) / "state.json"

    def skipped_log_path(self, platform: str) -> Path:
        return self.platform_root(platform) / "raw" / "skipped.jsonl"
