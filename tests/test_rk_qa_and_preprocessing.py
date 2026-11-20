"""Тесты модуля РК и ВИК: 16-бит 3-оконная нормализация, тайлинг, двухуровневый QA и 2D/3D ВИК."""

from __future__ import annotations

import numpy as np

from heimdall_core.schemas import DefectMetricsMM, DepthMeasurementStatus, DetectionItem, QAGateStatus, VIKCaptureMode
from modules.rk.src.image_qa import evaluate_rk_quality_gate
from modules.rk.src.preprocessor import (
    generate_tiles,
    map_tile_box_to_global,
    nms_merge_boxes,
    normalize_to_three_window_pseudo_rgb,
)
from modules.vik.src.metrology import apply_vik_metrology, measure_seam_width_sections


def test_rk_16bit_three_window_and_tiling_stitching() -> None:
    # Создаём синтетический 16-битный кадр со слабым контрастом внутри шва
    rng = np.random.default_rng(7)
    img16 = rng.normal(loc=28000, scale=200, size=(800, 1400)).clip(0, 65535).astype(np.uint16)
    img16[350:450, :] += 4000  # валик усиления
    img16[395:402, 500:580] -= 900  # тонкий непровар внутри 16-битного динамического диапазона

    pseudo = normalize_to_three_window_pseudo_rgb(img16, bit_depth=16)
    assert pseudo.shape == (800, 1400, 3)
    assert pseudo.dtype == np.float32
    assert 0.0 <= float(pseudo.min()) <= float(pseudo.max()) <= 1.0

    tiles = generate_tiles(pseudo, tile_size=640, overlap_ratio=0.25)
    assert len(tiles) >= 6
    global_box = map_tile_box_to_global([10.0, 20.0, 50.0, 40.0], tiles[1])
    assert global_box[0] >= tiles[1].x0

    merged = nms_merge_boxes(
        [
            ([100.0, 100.0, 140.0, 120.0], 0.92, "crack"),
            ([102.0, 101.0, 141.0, 121.0], 0.85, "crack"),
        ]
    )
    assert len(merged) == 1


def test_rk_qa_gate_warns_when_srb_missing_instead_of_fabricating() -> None:
    rng = np.random.default_rng(1)
    img = rng.normal(loc=30000, scale=150, size=(200, 400)).clip(0, 65535).astype(np.uint16)
    qa_unconfirmed = evaluate_rk_quality_gate(img, bit_depth=16, sr_b_um=None, engineer_confirmed=False)
    assert qa_unconfirmed.status == QAGateStatus.NEEDS_CONFIRMATION

    qa_with_srb = evaluate_rk_quality_gate(img, bit_depth=16, sr_b_um=100.0, iqi_detected="W12", iqi_required="W12")
    assert qa_with_srb.status == QAGateStatus.PASS


def test_vik_metrology_2d_vs_3d_mode() -> None:
    mask = np.zeros((100, 200), dtype=np.uint8)
    mask[20:70, :] = 1  # ширина 50 px -> 5.0 мм при scale=10 px/mm
    mean_w, sections = measure_seam_width_sections(mask, scale_px_per_mm=10.0, n_sections=10)
    assert mean_w == 5.0 and len(sections) == 10

    det_2d = DetectionItem(
        defect_id="v1",
        gost_code="5011",
        canonical_class="undercut",
        display_name_ru="Подрез",
        confidence=0.9,
        geometry_canvas={"bbox_px": [10, 15, 60, 25]},
        metrics_mm=DefectMetricsMM(),
    )
    apply_vik_metrology([det_2d], VIKCaptureMode.MODE_2D_RGB, scale_px_per_mm=10.0)
    assert det_2d.metrics_mm.length_mm == 5.0
    assert det_2d.metrics_mm.depth_status == DepthMeasurementStatus.REQUIRES_MANUAL_USHS3_INPUT
    assert det_2d.metrics_mm.height_delta_h_mm is None

    height_map = np.zeros((100, 200), dtype=np.float32)
    height_map[18:22, 20:40] = -0.35
    det_3d = det_2d.model_copy(deep=True)
    apply_vik_metrology([det_3d], VIKCaptureMode.MODE_3D_PROFILE, scale_px_per_mm=10.0, height_map_mm=height_map)
    assert det_3d.metrics_mm.depth_status == DepthMeasurementStatus.MEASURED_3D
    assert det_3d.metrics_mm.height_delta_h_mm == 0.35
