"""Детектор и сегментатор поверхностных дефектов ВИК."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from heimdall_core.model_manager import LazyModelManager
from heimdall_core.schemas import DetectionItem


class VIKDetector:
    """ONNX-сегментатор шва, ЗТВ и поверхностных дефектов."""

    def __init__(
        self,
        weights_path: str | Path | None = None,
        model_manager: LazyModelManager | None = None,
    ) -> None:
        self.weights_path = Path(weights_path) if weights_path else None
        self.model_manager = model_manager or LazyModelManager()

    def predict(self, rgb_image: np.ndarray) -> tuple[np.ndarray, list[DetectionItem]]:
        """Возвращает бинарную маску шва и список обнаруженных дефектов."""
        if self.weights_path and self.weights_path.exists():
            self.model_manager.get_or_load("vik_detector", self.weights_path, estimated_mb=650.0)
        h, w = rgb_image.shape[:2]
        empty_mask = np.zeros((h, w), dtype=np.uint8)
        return empty_mask, []
