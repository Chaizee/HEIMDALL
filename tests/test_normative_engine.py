"""Тесты нормативного движка ГОСТ (ВИК 5817, РК 23055, УЗК 55724/32569)."""

from __future__ import annotations

from heimdall_core.normative import NormativeRulesEngine
from heimdall_core.profiles import load_enterprise_profile
from heimdall_core.schemas import (
    DefectMetricsMM,
    DepthMeasurementStatus,
    DetectionItem,
    ReviewDecision,
    Verdict,
    WeldContext,
)


def test_vik_undercut_04mm_at_t12_level_b_is_not_falsely_rejected() -> None:
    """Проверяет исправление логической ошибки ТЗ_ВИК: 0.4 мм <= min(0.05*12, 0.5) = 0.5 мм."""
    profile = load_enterprise_profile()
    engine = NormativeRulesEngine()
    ctx = WeldContext(wall_thickness_t_mm=12.0, target_quality_level="B", weld_width_mm=18.0)
    det = DetectionItem(
        defect_id="det_1",
        gost_code="5011",
        canonical_class="undercut",
        display_name_ru="Подрез",
        confidence=0.95,
        metrics_mm=DefectMetricsMM(length_mm=14.5, height_delta_h_mm=0.4, depth_status=DepthMeasurementStatus.MEASURED_3D),
    )

    ev = engine.evaluate_vik([det], ctx, profile)
    # 0.4 мм не превышает допуск 0.5 мм, но попадает в пограничную зону (0.4 >= 0.8 * 0.5)
    assert ev.verdict == Verdict.RECONTROL
    assert ev.requires_engineer_review is True
    assert det.normative_item_verdict == "BORDERLINE"


def test_vik_misalignment_507_differs_across_levels_b_c_d() -> None:
    """Проверяет исправленные формулы кода 507 по ГОСТ Р ИСО 5817 для t > 3 мм."""
    profile = load_enterprise_profile()
    engine = NormativeRulesEngine()
    det = DetectionItem(
        defect_id="det_507",
        gost_code="507",
        canonical_class="misalignment",
        display_name_ru="Линейное смещение кромок",
        confidence=0.92,
        metrics_mm=DefectMetricsMM(height_delta_h_mm=2.4, depth_status=DepthMeasurementStatus.MEASURED_3D),
    )

    # При t = 20 мм: B <= 2.0 мм (брак), C <= 3.0 мм (погранично/годен), D <= 5.0 мм (годен)
    ev_b = engine.evaluate_vik([det.model_copy(deep=True)], WeldContext(wall_thickness_t_mm=20.0, target_quality_level="B"), profile)
    ev_c = engine.evaluate_vik([det.model_copy(deep=True)], WeldContext(wall_thickness_t_mm=20.0, target_quality_level="C"), profile)
    ev_d = engine.evaluate_vik([det.model_copy(deep=True)], WeldContext(wall_thickness_t_mm=20.0, target_quality_level="D"), profile)

    assert ev_b.verdict == Verdict.REJECT
    assert ev_c.verdict != Verdict.REJECT
    assert ev_d.verdict == Verdict.ACCEPT


def test_vik_2d_missing_depth_forces_manual_check() -> None:
    """В 2D-режиме при отсутствии замера глубины подрез переводится на ручной замер УШС-3."""
    profile = load_enterprise_profile()
    engine = NormativeRulesEngine()
    ctx = WeldContext(wall_thickness_t_mm=12.0, target_quality_level="B")
    det = DetectionItem(
        defect_id="det_2d",
        gost_code="5011",
        canonical_class="undercut",
        display_name_ru="Подрез",
        confidence=0.91,
        metrics_mm=DefectMetricsMM(length_mm=10.0, height_delta_h_mm=None, depth_status=DepthMeasurementStatus.REQUIRES_MANUAL_USHS3_INPUT),
    )
    ev = engine.evaluate_vik([det], ctx, profile)
    assert ev.verdict == Verdict.RECONTROL
    assert ev.requires_engineer_review is True
    assert det.normative_item_verdict == "NEEDS_MANUAL_MEASUREMENT"


def test_rk_sliding_100mm_window_and_pore_chains() -> None:
    """Проверяет скользящее окно 100 мм, подсчёт площади и цепочку пор (< 3d) по ГОСТ 23055-78."""
    profile = load_enterprise_profile()
    engine = NormativeRulesEngine()
    ctx = WeldContext(wall_thickness_t_mm=12.0, weld_width_mm=12.0, target_quality_class=3)

    # Две поры диаметром 1.5 мм с зазором 2.0 мм (< 3 * 1.5 = 4.5 мм -> цепочка пор)
    p1 = DetectionItem(
        defect_id="p1",
        gost_code="2011",
        canonical_class="gas_pore",
        display_name_ru="Газовая пора",
        confidence=0.96,
        metrics_mm=DefectMetricsMM(x_center=50.0, diameter_mm=1.5),
    )
    p2 = DetectionItem(
        defect_id="p2",
        gost_code="2011",
        canonical_class="gas_pore",
        display_name_ru="Газовая пора",
        confidence=0.95,
        metrics_mm=DefectMetricsMM(x_center=53.5, diameter_mm=1.5),
    )

    ev = engine.evaluate_rk([p1, p2], ctx, profile)
    assert ev.verdict == Verdict.ACCEPT
    assert ev.metrics_summary["pore_chains_detected"] == 1
    assert ev.assigned_quality_class in {1, 2, 3}

    # Если добавить трещину 100, соединение бракуется во всех классах 1..7
    crack = DetectionItem(
        defect_id="c1",
        gost_code="100",
        canonical_class="crack",
        display_name_ru="Трещина",
        confidence=0.99,
        metrics_mm=DefectMetricsMM(x_start=10.0, x_end=22.0, length_mm=12.0),
    )
    ev_crack = engine.evaluate_rk([p1, p2, crack], ctx, profile)
    assert ev_crack.verdict == Verdict.REJECT
    assert ev_crack.assigned_quality_class is None

    # Если инженер отклонил трещину как ложное срабатывание, она исключается из оценки
    crack.review_decision = ReviewDecision.REJECTED_FP
    ev_after_fp = engine.evaluate_rk([p1, p2, crack], ctx, profile)
    assert ev_after_fp.verdict == Verdict.ACCEPT


def test_uzk_gost_55724_s_eq_and_planar_zero_tolerance() -> None:
    """Проверяет отбраковку УЗК по ГОСТ Р 55724 и табл. 12.3 ГОСТ 32569-2013."""
    profile = load_enterprise_profile()
    engine = NormativeRulesEngine()
    ctx = WeldContext(wall_thickness_t_mm=14.0, pipeline_category="Category_I")

    pore = DetectionItem(
        defect_id="u_pore",
        gost_code="2011",
        canonical_class="gas_pore",
        display_name_ru="Пора",
        zone="Fill_1",
        confidence=0.92,
        metrics_mm=DefectMetricsMM(length_mm=2.0, depth_z_mm=11.2, equivalent_area_sq_mm=0.9, max_amplitude_db_above_dac=-3.2),
    )
    ev_ok = engine.evaluate_uzk([pore], ctx, profile)
    assert ev_ok.verdict == Verdict.ACCEPT

    lof = DetectionItem(
        defect_id="u_lof",
        gost_code="401",
        canonical_class="lack_of_fusion",
        display_name_ru="Несплавление",
        zone="Fill_2",
        confidence=0.97,
        metrics_mm=DefectMetricsMM(length_mm=35.0, depth_z_mm=8.4, equivalent_area_sq_mm=3.8, max_amplitude_db_above_dac=4.8),
    )
    ev_reject = engine.evaluate_uzk([pore, lof], ctx, profile)
    assert ev_reject.verdict == Verdict.REJECT
    assert lof.normative_item_verdict == "UNACCEPTABLE"
