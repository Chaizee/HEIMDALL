"""16-битный загрузчик, 3-оконная псевдо-RGB нормализация и тайлинг/склейка РК."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


@dataclass
class RadiographAsset:
    """Декодированный радиографический кадр с сохранением исходной разрядности."""

    array: np.ndarray
    bit_depth: int
    pixel_spacing_mm: float | None = None
    sr_b_um: float | None = None
    metadata: dict[str, Any] | None = None


@dataclass
class TilePatch:
    """Фрагмент полноформатной рентгенограммы и его смещение."""

    x0: int
    y0: int
    tensor: np.ndarray


def load_radiograph(path: str | Path, *, max_pixels: int | None = None) -> RadiographAsset:
    """Загружает DICONDE/DICOM, 16-бит TIFF/PNG или 8-бит изображение без потери разрядности."""
    p = Path(path)
    if p.suffix.lower() in {".dcm", ".diconde"}:
        import pydicom  # type: ignore

        ds = pydicom.dcmread(str(p))
        if max_pixels is not None and (
            int(ds.Rows) * int(ds.Columns) > max_pixels
            or int(getattr(ds, "NumberOfFrames", 1) or 1) != 1
            or int(getattr(ds, "SamplesPerPixel", 1)) not in (1, 3)
        ):
            raise ValueError("Unsupported radiograph dimensions")
        arr = ds.pixel_array
        bits = int(getattr(ds, "BitsStored", 16 if arr.dtype == np.uint16 else 8))
        spacing = getattr(ds, "ImagerPixelSpacing", None) or getattr(ds, "PixelSpacing", None)
        px_mm = float(spacing[0]) if spacing else None
        return RadiographAsset(array=arr, bit_depth=bits, pixel_spacing_mm=px_mm)

    with Image.open(p) as img:
        if max_pixels is not None and img.width * img.height > max_pixels:
            raise ValueError("Unsupported radiograph dimensions")
        if img.mode in {"1", "P", "PA", "CMYK"}:
            img = img.convert("RGB")
        arr = np.asarray(img)
        if arr.dtype == np.uint16 or img.mode in {"I;16", "I;16L", "I;16B", "I"}:
            bit_depth = 16
        else:
            bit_depth = 8
        return RadiographAsset(array=arr, bit_depth=bit_depth)


def _robust_window(arr: np.ndarray, p_low: float, p_high: float) -> np.ndarray:
    lo = float(np.percentile(arr, p_low))
    hi = float(np.percentile(arr, p_high))
    if hi <= lo:
        return np.zeros_like(arr, dtype=np.float32)
    norm = np.clip((arr - lo) / (hi - lo), 0.0, 1.0)
    return norm.astype(np.float32)


def normalize_to_three_window_pseudo_rgb(image: np.ndarray, bit_depth: int = 16) -> np.ndarray:
    """Преобразует 16-битный (или 8-битный) кадр в 3-канальный float32 [0..1] без потери тонкого контраста."""
    gray = image.mean(axis=2) if image.ndim == 3 else image
    gray_f = gray.astype(np.float32)
    scale_max = float((1 << min(bit_depth, 16)) - 1) if bit_depth > 8 else 255.0

    # Канал 0: логарифмическая оптическая плотность
    ch_log = np.log1p(np.maximum(0.0, gray_f)) / np.log1p(max(scale_max, 1.0))
    # Канал 1: широкое окно 1..99 перцентиль
    ch_wide = _robust_window(gray_f, 1.0, 99.0)
    # Канал 2: узкое контрастное окно 15..85 перцентиль (подчёркивает микротрещины внутри валика)
    ch_tight = _robust_window(gray_f, 15.0, 85.0)
    return np.stack([ch_log.astype(np.float32), ch_wide, ch_tight], axis=-1)


def generate_tiles(
    tensor_hwc: np.ndarray,
    tile_size: int = 640,
    overlap_ratio: float = 0.25,
) -> list[TilePatch]:
    """Нарезает длинномерную полосу шва скользящим окном с перекрытием."""
    h, w = tensor_hwc.shape[:2]
    if h <= tile_size and w <= tile_size:
        return [TilePatch(x0=0, y0=0, tensor=tensor_hwc)]

    stride = max(1, int(tile_size * (1.0 - overlap_ratio)))
    ys = list(range(0, max(1, h - tile_size + 1), stride))
    xs = list(range(0, max(1, w - tile_size + 1), stride))
    if ys[-1] + tile_size < h:
        ys.append(max(0, h - tile_size))
    if xs[-1] + tile_size < w:
        xs.append(max(0, w - tile_size))

    patches: list[TilePatch] = []
    for y0 in ys:
        for x0 in xs:
            patch = tensor_hwc[y0 : min(h, y0 + tile_size), x0 : min(w, x0 + tile_size)]
            patches.append(TilePatch(x0=x0, y0=y0, tensor=patch))
    return patches


def map_tile_box_to_global(box_xyxy: list[float], tile: TilePatch) -> list[float]:
    """Переводит координаты бокса из локальной системы тайла в глобальные координаты снимка."""
    return [
        box_xyxy[0] + tile.x0,
        box_xyxy[1] + tile.y0,
        box_xyxy[2] + tile.x0,
        box_xyxy[3] + tile.y0,
    ]


def nms_merge_boxes(
    boxes_with_scores: list[tuple[list[float], float, str]],
    iou_threshold: float = 0.45,
) -> list[tuple[list[float], float, str]]:
    """Объединяет дублирующиеся предсказания на границах перекрывающихся тайлов."""
    if not boxes_with_scores:
        return []
    ordered = sorted(boxes_with_scores, key=lambda item: item[1], reverse=True)
    kept: list[tuple[list[float], float, str]] = []

    def _iou(a: list[float], b: list[float]) -> float:
        ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
        ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
        inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
        area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
        area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
        union = area_a + area_b - inter
        return inter / union if union > 0 else 0.0

    for cand in ordered:
        if all(_iou(cand[0], prev[0]) < iou_threshold or cand[2] != prev[2] for prev in kept):
            kept.append(cand)
    return kept
