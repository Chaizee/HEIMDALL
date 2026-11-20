"""Метрология ВИК с честным разделением Mode 2D RGB и Mode 3D Laser/Structured-Light."""

from __future__ import annotations

import numpy as np

from heimdall_core.schemas import DepthMeasurementStatus, DetectionItem, VIKCaptureMode

_DEPTH_DEPENDENT_CLASSES = {"undercut", "excess_weld", "misalignment", "crater"}


def solve_scale_from_reference_span(pixel_span: float, known_mm: float) -> float:
    """Рассчитывает пространственный масштаб px/mm по реперной метке."""
    if pixel_span <= 0 or known_mm <= 0:
        raise ValueError("Reference pixel span and known physical mm must be positive.")
    return round(float(pixel_span / known_mm), 4)


def measure_seam_width_sections(
    seam_mask: np.ndarray,
    scale_px_per_mm: float,
    n_sections: int = 10,
) -> tuple[float, list[float]]:
    """Измеряет ширину валика шва в n_sections поперечных сечениях (мм)."""
    if seam_mask.ndim != 2 or seam_mask.shape[1] == 0 or scale_px_per_mm <= 0:
        return 0.0, []
    cols = np.linspace(0, seam_mask.shape[1] - 1, num=max(1, n_sections), dtype=int)
    widths_mm: list[float] = []
    for col in cols:
        active_px = int(np.count_nonzero(seam_mask[:, col]))
        if active_px > 0:
            widths_mm.append(round(active_px / scale_px_per_mm, 3))
    mean_w = round(float(np.mean(widths_mm)), 3) if widths_mm else 0.0
    return mean_w, widths_mm


def apply_vik_metrology(
    detections: list[DetectionItem],
    capture_mode: VIKCaptureMode,
    scale_px_per_mm: float | None,
    height_map_mm: np.ndarray | None = None,
) -> list[DetectionItem]:
    """Пересчитывает геометрию дефектов ВИК в мм без фальсификации глубины в 2D-режиме."""
    for det in detections:
        bbox = det.geometry_canvas.bbox_px
        if bbox and len(bbox) == 4 and scale_px_per_mm and scale_px_per_mm > 0:
            dx = abs(bbox[2] - bbox[0]) / scale_px_per_mm
            dy = abs(bbox[3] - bbox[1]) / scale_px_per_mm
            det.metrics_mm.length_mm = round(max(dx, dy), 3)
            det.metrics_mm.width_mm = round(min(dx, dy), 3)

        if det.canonical_class in _DEPTH_DEPENDENT_CLASSES:
            if capture_mode == VIKCaptureMode.MODE_3D_PROFILE and height_map_mm is not None and bbox and len(bbox) == 4:
                x1, y1, x2, y2 = [max(0, int(v)) for v in bbox]
                patch = height_map_mm[y1 : max(y1 + 1, y2), x1 : max(x1 + 1, x2)]
                if patch.size > 0:
                    det.metrics_mm.height_delta_h_mm = round(float(np.max(np.abs(patch))), 3)
                    det.metrics_mm.depth_status = DepthMeasurementStatus.MEASURED_3D
                    continue
            if det.metrics_mm.height_delta_h_mm is None:
                det.metrics_mm.depth_status = DepthMeasurementStatus.REQUIRES_MANUAL_USHS3_INPUT
        else:
            det.metrics_mm.depth_status = DepthMeasurementStatus.NOT_APPLICABLE

    return detections
