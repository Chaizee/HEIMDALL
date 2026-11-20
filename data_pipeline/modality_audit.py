"""Аудит модальности (РК рентгенограмма vs цветное фото ВИК) и реальной битности изображений."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import numpy as np
from PIL import Image


class ModalityDecision(str, Enum):
    """Классификация модальности входного изображения."""

    RADIOGRAPH = "RADIOGRAPH"
    RGB_SURFACE_PHOTO = "RGB_SURFACE_PHOTO"
    UNCERTAIN_MODALITY = "UNCERTAIN_MODALITY"


@dataclass(frozen=True)
class ModalityInspection:
    """Результат аудита модальности и фактической разрядности изображения."""

    modality: ModalityDecision
    recommended_pool: str
    container_bit_depth: int
    effective_unique_levels: int
    is_fake_16bit: bool
    mean_chroma_diff: float
    p95_chroma_diff: float
    reason: str


def inspect_array_modality(arr: np.ndarray, container_bit_depth: int = 8) -> ModalityInspection:
    """Определяет по матрице пикселей, является ли изображение рентгенограммой или цветным фото."""
    if arr.ndim == 2:
        unique_levels = int(np.unique(arr).size)
        is_fake_16 = container_bit_depth > 8 and (unique_levels <= 256 or int(arr.max(initial=0)) <= 255)
        return ModalityInspection(
            modality=ModalityDecision.RADIOGRAPH,
            recommended_pool="RK",
            container_bit_depth=container_bit_depth,
            effective_unique_levels=unique_levels,
            is_fake_16bit=is_fake_16,
            mean_chroma_diff=0.0,
            p95_chroma_diff=0.0,
            reason="Одноканальное полутоновое изображение",
        )

    rgb = arr[:, :, :3].astype(np.float32)
    rg = np.abs(rgb[:, :, 0] - rgb[:, :, 1])
    gb = np.abs(rgb[:, :, 1] - rgb[:, :, 2])
    rb = np.abs(rgb[:, :, 0] - rgb[:, :, 2])
    chroma_diff = np.maximum(np.maximum(rg, gb), rb)
    mean_chroma = float(np.mean(chroma_diff))
    p95_chroma = float(np.percentile(chroma_diff, 95.0))
    gray_proxy = rgb.mean(axis=2).astype(np.uint16 if container_bit_depth > 8 else np.uint8)
    unique_levels = int(np.unique(gray_proxy).size)
    is_fake_16 = container_bit_depth > 8 and unique_levels <= 256

    # У чёрно-белой плёнки или слегка тонированного серого рентгена разброс между каналами мал;
    # цветная фотография шва (ржавчина, побежалость, фон цеха) имеет выраженную цветность.
    if mean_chroma <= 2.5 and p95_chroma <= 8.0:
        return ModalityInspection(
            modality=ModalityDecision.RADIOGRAPH,
            recommended_pool="RK",
            container_bit_depth=container_bit_depth,
            effective_unique_levels=unique_levels,
            is_fake_16bit=is_fake_16,
            mean_chroma_diff=round(mean_chroma, 3),
            p95_chroma_diff=round(p95_chroma, 3),
            reason="Ахроматический RGB-снимок (рентгенограмма в RGB-контейнере)",
        )
    if mean_chroma >= 10.0 or p95_chroma >= 28.0:
        return ModalityInspection(
            modality=ModalityDecision.RGB_SURFACE_PHOTO,
            recommended_pool="VIK_CANDIDATE",
            container_bit_depth=container_bit_depth,
            effective_unique_levels=unique_levels,
            is_fake_16bit=is_fake_16,
            mean_chroma_diff=round(mean_chroma, 3),
            p95_chroma_diff=round(p95_chroma, 3),
            reason="Высокая цветность: фотография поверхности (карантин из РК в ВИК)",
        )
    return ModalityInspection(
        modality=ModalityDecision.UNCERTAIN_MODALITY,
        recommended_pool="QUARANTINE",
        container_bit_depth=container_bit_depth,
        effective_unique_levels=unique_levels,
        is_fake_16bit=is_fake_16,
        mean_chroma_diff=round(mean_chroma, 3),
        p95_chroma_diff=round(p95_chroma, 3),
        reason="Слабое тонирование или цветные маркеры на снимке: требует ручной проверки",
    )


def inspect_image_modality(image_path: str | Path) -> ModalityInspection:
    """Читает файл изображения и проверяет его модальность и фактическую разрядность."""
    with Image.open(image_path) as img:
        arr = np.asarray(img)
        bit_depth = 16 if (arr.dtype == np.uint16 or img.mode in {"I;16", "I;16L", "I;16B", "I"}) else 8
    return inspect_array_modality(arr, container_bit_depth=bit_depth)
