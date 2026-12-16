"""OCR 工序：对帖子记录里的本地图片做文字识别，结果写回 ImageRef.ocr_text。"""
from __future__ import annotations

from pathlib import Path

from backend.ocr.engine import build_ocr_engine


def enrich_record_with_ocr(record, storage=None, settings: dict | None = None, token=None) -> int:
    """对 record 中已下载到本地的图片执行 OCR（原地修改），返回处理过的图片数。"""
    settings = settings or {}
    ocr_cfg = settings.get("ocr") or {}
    if not bool(ocr_cfg.get("enabled", True)):
        return 0
    raw_max = ocr_cfg.get("max_images_per_thread")
    max_images = 100 if raw_max is None else int(raw_max)
    if max_images <= 0:
        return 0

    engine = None
    done = 0
    for post in record.posts:
        for image in post.images:
            if token:
                token.check()
            if done >= max_images:
                return done
            local = (image.local_path or "").strip()
            if not local:
                continue
            path = Path(local)
            if not path.exists():
                continue
            if (image.ocr_text or "").strip():
                done += 1
                continue
            if engine is None:
                engine = build_ocr_engine(settings)
                if engine is None:
                    return 0
            try:
                text = engine.extract_text(path)
            except Exception:
                text = ""
            image.ocr_text = (text or "").strip()
            done += 1
    return done
