"""Тесты маршрутизации TriageEngine и адаптеров совместимости legacy JSON-контрактов."""

from __future__ import annotations

from heimdall_core.contracts import (
    from_legacy_rk_json,
    from_legacy_uzk_json,
    from_legacy_vik_json,
    to_legacy_rk_json,
    to_legacy_uzk_json,
    to_legacy_vik_json,
)
from heimdall_core.normative import NormativeRulesEngine
from heimdall_core.profiles import load_enterprise_profile
from heimdall_core.schemas import (
    DefectMetricsMM,
    DefectSuperclass,
    DetectionItem,
    StudyStatus,
    TriageState,
    WeldContext,
)
from heimdall_core.triage import TriageEngine


def test_triage_routes_uncertain_critical_and_unspecified_to_needs_review() -> None:
    """Проверяет перевод пограничной уверенности и неспецифицированных классов в NEEDS_REVIEW."""
    profile = load_enterprise_profile()
    norm_engine = NormativeRulesEngine()
    triage = TriageEngine()
    ctx = WeldContext(wall_thickness_t_mm=12.0, target_quality_class=3)

    suspected_lop = DetectionItem(
        defect_id="d_lop",
        gost_code="4021",
        canonical_class="root_lack_of_penetration",
        superclass=DefectSuperclass.PLANAR_CRITICAL,
        display_name_ru="Возможный непровар",
        confidence=0.58,
        metrics_mm=DefectMetricsMM(x_start=120.0, x_end=128.2, length_mm=8.2),
    )
    unspecified_inc = DetectionItem(
        defect_id="d_inc",
        gost_code=None,
        canonical_class="inclusion_unspecified",
        superclass=DefectSuperclass.INCLUSION,
        display_name_ru="Включение",
        confidence=0.91,
        requires_hitl_disambiguation=True,
        metrics_mm=DefectMetricsMM(x_start=200.0, x_end=203.0, length_mm=3.0),
    )

    norm = norm_engine.evaluate_rk([suspected_lop, unspecified_inc], ctx, profile)
    detections, status = triage.apply([suspected_lop, unspecified_inc], norm, profile)

    assert status == StudyStatus.NEEDS_REVIEW
    assert detections[0].triage_state == TriageState.NEEDS_REVIEW
    assert detections[1].triage_state == TriageState.NEEDS_REVIEW


def test_legacy_contract_roundtrips_preserve_key_fields_and_y_offset() -> None:
    """Проверяет совместимость канонического формата с контрактами раздела 9 всех трёх ТЗ."""
    ctx = WeldContext(wall_thickness_t_mm=14.0, pipe_diameter_od_mm=325.0)

    vik_legacy = {
        "image_id": "seam_042.jpg",
        "metadata": {"wall_thickness_t_mm": 14.0, "pipe_diameter_mm": 325.0, "scale_px_per_mm": 18.4},
        "weld_geometry": {"seam_width_mean_mm": 18.2},
        "defects_detected": [
            {
                "gost_code": 5011,
                "name": "undercut",
                "confidence": 0.96,
                "bbox": [10, 20, 100, 40],
                "length_mm": 14.5,
                "estimated_depth_mm": 0.4,
                "severity": "ACCEPTABLE",
            }
        ],
        "normative_verdict": {"target_level": "Level_B", "status": "ACCEPT", "reject_reasons": [], "applicable_standard": "ГОСТ Р ИСО 5817-2021"},
    }
    vik_canon = from_legacy_vik_json(vik_legacy, ctx)
    vik_back = to_legacy_vik_json(vik_canon)
    assert vik_back["image_id"] == "seam_042.jpg"
    assert vik_back["defects_detected"][0]["gost_code"] == 5011

    rk_legacy = {
        "image_id": "weld_108.tif",
        "qa_status": {"standard": "ГОСТ ISO 17636-2-2017", "target_class": "Class_B", "snr_normalized": 84.2, "wire_iqi_detected": "W12", "wire_required": "W12", "image_acceptable_for_inspection": True},
        "weld_seam_length_mm": 480.0,
        "defects_found": [
            {"gost_code": 4021, "type": "root_lack_of_penetration", "confidence": 0.98, "coords_mm": {"x_start": 124.0, "x_end": 158.0, "length_mm": 34.0}, "severity": "CRITICAL"}
        ],
        "gost_23055_evaluation": {"evaluation_section_length_mm": 100.0, "max_pore_area_percentage_on_100mm": 1.8, "assigned_quality_class": 4, "verdict": "REJECT", "reject_reasons": ["Превышен допуск"]},
    }
    rk_canon = from_legacy_rk_json(rk_legacy, ctx)
    rk_back = to_legacy_rk_json(rk_canon)
    assert rk_back["qa_status"]["wire_iqi_detected"] == "W12"
    assert rk_back["defects_found"][0]["gost_code"] == 4021

    uzk_legacy = {
        "scan_id": "pipe_325.nde",
        "weld_parameters": {"thickness_t_mm": 14.0, "bevel_type": "V-bevel"},
        "defects_detected": [
            {
                "gost_code": 401,
                "type": "lack_of_fusion",
                "zone": "Fill_2",
                "confidence": 0.97,
                "coordinates_mm": {
                    "x_weld_axis_start": 320.0,
                    "x_weld_axis_end": 355.0,
                    "y_transverse_offset_mm": -4.2,
                    "delta_L_length_mm": 35.0,
                    "depth_z_mm": 8.4,
                    "height_delta_h_mm": 2.1,
                },
                "acoustic_metrics": {"max_amplitude_db_above_dac": 4.8, "equivalent_area_s_sq_mm": 3.8},
                "severity": "CRITICAL",
            }
        ],
        "normative_evaluation": {"standard": "ГОСТ Р 55724-2013", "pipeline_category": "Category_I", "verdict": "REJECT", "reasons": ["LoF"]},
    }
    uzk_canon = from_legacy_uzk_json(uzk_legacy, ctx)
    uzk_back = to_legacy_uzk_json(uzk_canon)
    assert uzk_back["defects_detected"][0]["coordinates_mm"]["y_transverse_offset_mm"] == -4.2
