"""用 RapidOCR 和 ONNX Runtime 做 CPU 推理，首次处理图片时加载模型。"""
from __future__ import annotations

import threading
import os
from pathlib import Path
from typing import Optional


class OcrUnavailable(RuntimeError):
    pass


class BaseOcrEngine:
    name = "base"

    def extract_text(self, image_path: Path) -> str:
        raise NotImplementedError


class RapidOcrEngine(BaseOcrEngine):
    name = "rapidocr"

    def __init__(self, min_score: float = 0.5):
        from rapidocr import RapidOCR

        params = {"EngineConfig.onnxruntime.intra_op_num_threads": 2}
        if model_dir := os.environ.get("MONITOR_OCR_MODELS"):
            params["Global.model_root_dir"] = model_dir
        self._engine = RapidOCR(params=params)
        self.min_score = float(min_score)

    def extract_text(self, image_path: Path) -> str:
        result = self._engine(image_path.read_bytes(), text_score=self.min_score)
        return "\n".join(text.strip() for text in (result.txts or ()) if text.strip())


_ENGINE_LOCK = threading.Lock()
_ENGINE_CACHE: dict[tuple[str, float], BaseOcrEngine] = {}


def build_ocr_engine(settings: dict) -> Optional[BaseOcrEngine]:
    ocr_cfg = settings.get("ocr") or {}
    engine_name = str(ocr_cfg.get("engine") or "rapidocr").strip().lower()
    if engine_name in ("none", "disabled", "off"):
        return None
    min_score = float(ocr_cfg.get("min_score", 0.5))
    key = (engine_name, min_score)
    with _ENGINE_LOCK:
        if key in _ENGINE_CACHE:
            return _ENGINE_CACHE[key]
        try:
            if engine_name == "rapidocr":
                engine: BaseOcrEngine = RapidOcrEngine(min_score=min_score)
            else:
                raise OcrUnavailable(f"不支持的 OCR 引擎：{engine_name}")
            _ENGINE_CACHE[key] = engine
            return engine
        except Exception as exc:
            raise OcrUnavailable(f"无法初始化 OCR：{exc}") from exc


def reset_ocr_cache() -> None:
    with _ENGINE_LOCK:
        _ENGINE_CACHE.clear()
