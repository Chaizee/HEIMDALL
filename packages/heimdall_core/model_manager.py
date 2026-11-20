"""Ленивый менеджер жизненного цикла ML-моделей с ограничением памяти (ONNX Runtime)."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class LoadedModelEntry:
    """Метаданные загруженной сессии инференса."""

    key: str
    weights_path: Path
    estimated_mb: float
    session: Any


class LazyModelManager:
    """Управляет загрузкой и LRU-выгрузкой ONNX-моделей в рамках лимита ОЗУ."""

    DEFAULT_PROVIDERS = [
        "CUDAExecutionProvider",
        "OpenVINOExecutionProvider",
        "DmlExecutionProvider",
        "CPUExecutionProvider",
    ]

    def __init__(self, max_memory_mb: float = 2500.0) -> None:
        self.max_memory_mb = max_memory_mb
        self._cache: OrderedDict[str, LoadedModelEntry] = OrderedDict()

    @property
    def current_memory_mb(self) -> float:
        return sum(entry.estimated_mb for entry in self._cache.values())

    def available_providers(self) -> list[str]:
        """Определяет доступные ONNX Runtime провайдеры на текущей машине."""
        try:
            import onnxruntime as ort  # type: ignore

            available = set(ort.get_available_providers())
            ordered = [p for p in self.DEFAULT_PROVIDERS if p in available]
            return ordered or ["CPUExecutionProvider"]
        except ImportError:
            return ["CPUExecutionProvider"]

    def get_or_load(self, key: str, weights_path: str | Path, estimated_mb: float = 650.0) -> Any:
        """Возвращает закэшированную ONNX-сессию или загружает её с LRU-вытеснением."""
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key].session

        path = Path(weights_path)
        if not path.exists():
            raise FileNotFoundError(f"ONNX weights not found: {path}")

        while self._cache and (self.current_memory_mb + estimated_mb > self.max_memory_mb):
            self._cache.popitem(last=False)

        import onnxruntime as ort  # type: ignore

        session = ort.InferenceSession(str(path), providers=self.available_providers())
        self._cache[key] = LoadedModelEntry(
            key=key,
            weights_path=path,
            estimated_mb=estimated_mb,
            session=session,
        )
        return session

    def unload(self, key: str) -> None:
        """Принудительно выгружает модель из кэша."""
        self._cache.pop(key, None)

    def clear(self) -> None:
        """Полностью очищает загруженные сессии."""
        self._cache.clear()
