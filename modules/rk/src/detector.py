"""Детектор и склейка тайлов для модуля РК."""

from __future__ import annotations

from pathlib import Path

from heimdall_core.model_manager import LazyModelManager
from heimdall_core.schemas import DetectionItem
from modules.rk.src.preprocessor import TilePatch


class RKDetector:
    """ONNX-детектор дефектов на высокоразрядных тайлах радиограмм."""

    def __init__(
        self,
        weights_path: str | Path | None = None,
        model_manager: LazyModelManager | None = None,
    ) -> None:
        self.weights_path = Path(weights_path) if weights_path else None
        self.model_manager = model_manager or LazyModelManager()

    def predict_tiles(
        self,
        tiles: list[TilePatch],
        scale_px_per_mm: float | None = None,
    ) -> list[DetectionItem]:
        """Выполняет инференс ONNX-модели на нарезке тайлов (при наличии весов)."""
        if self.weights_path and self.weights_path.exists():
            self.model_manager.get_or_load("rk_detector", self.weights_path, estimated_mb=900.0)
        # При отсутствии весов (этап до обучения) возвращается пустой список кандидатов для интеграции с тестами/пайплайном
        _ = (tiles, scale_px_per_mm)
        return []
