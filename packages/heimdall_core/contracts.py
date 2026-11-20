"""Единый интерфейс модулей НК и адаптеры обратной совместимости с JSON-контрактами ТЗ."""

from __future__ import annotations

from typing import Any, Callable, Protocol, runtime_checkable

from heimdall_core.profiles import EnterpriseProfile
from heimdall_core.schemas import (
    CalibrationInfo,
    CanvasGeometry,
    DefectMetricsMM,
    DetectionItem,
    HeimdallAnalysisResult,
    NDTMethod,
    NormativeEvaluation,
    QACheckItem,
    QACheckStatus,
    QAGateResult,
    QAGateStatus,
    TriageState,
    Verdict,
    WeldContext,
)


@runtime_checkable
class InspectionEngine(Protocol):
    """Общий контракт плагина метода НК (ВИК, РК, УЗК)."""

    method: NDTMethod

    def validate_input(self, asset_path: str, context: WeldContext) -> QAGateResult:
        """Выполняет входной аудит качества исходного файла."""
        ...

    def run(
        self,
        asset_path: str,
        context: WeldContext,
        profile: EnterpriseProfile,
        study_id: str = "study_demo",
        progress_cb: Callable[[int, str], None] | None = None,
    ) -> HeimdallAnalysisResult:
        """Запускает полный сквозной конвейер анализа и нормативной оценки."""
        ...


_GOST_SEVERITY_TO_ITEM_VERDICT = {
    "CRITICAL": "UNACCEPTABLE",
    "ACCEPTABLE": "ACCEPTABLE",
}


def _verdict_to_legacy_str(verdict: Verdict) -> str:
    return "ACCEPT" if verdict == Verdict.ACCEPT else "REJECT"


def to_legacy_vik_json(result: HeimdallAnalysisResult) -> dict[str, Any]:
    """Преобразует канонический результат ВИК в формат раздела 9 ТЗ_ВИК.md."""
    defects_payload = []
    for det in result.detections:
        defects_payload.append(
            {
                "gost_code": int(det.gost_code) if det.gost_code and det.gost_code.isdigit() else det.gost_code,
                "name": det.canonical_class,
                "confidence": round(det.confidence, 4),
                "bbox": det.geometry_canvas.bbox_px or [],
                "length_mm": det.metrics_mm.length_mm or 0.0,
                "estimated_depth_mm": det.metrics_mm.height_delta_h_mm,
                "depth_status": det.metrics_mm.depth_status.value,
                "severity": det.normative_item_verdict,
            }
        )
    return {
        "image_id": result.scan_or_image_id,
        "metadata": {
            "wall_thickness_t_mm": result.context.wall_thickness_t_mm,
            "pipe_diameter_mm": result.context.pipe_diameter_od_mm,
            "scale_px_per_mm": result.calibration.scale_px_per_mm,
        },
        "weld_geometry": result.method_specific.get("weld_geometry", {}),
        "defects_detected": defects_payload,
        "normative_verdict": {
            "target_level": f"Level_{result.context.target_quality_level}",
            "status": _verdict_to_legacy_str(result.normative_evaluation.verdict),
            "reject_reasons": result.normative_evaluation.reasons,
            "applicable_standard": ", ".join(result.normative_evaluation.applicable_standards),
        },
    }


def from_legacy_vik_json(
    payload: dict[str, Any],
    context: WeldContext,
    study_id: str = "legacy_vik",
) -> HeimdallAnalysisResult:
    """Импортирует JSON формата раздела 9 ТЗ_ВИК.md в каноническую модель."""
    meta = payload.get("metadata", {})
    cal = CalibrationInfo(
        scale_px_per_mm=meta.get("scale_px_per_mm"),
        scale_source="legacy_vik",
        depth_measurable=False,
    )
    detections = []
    for idx, item in enumerate(payload.get("defects_detected", []), start=1):
        sev = str(item.get("severity", "NEEDS_EVALUATION"))
        detections.append(
            DetectionItem(
                defect_id=f"det_{idx:03d}",
                gost_code=str(item.get("gost_code")) if item.get("gost_code") is not None else None,
                canonical_class=item.get("name", "defect_unspecified"),
                display_name_ru=item.get("name", "Дефект ВИК"),
                confidence=float(item.get("confidence", 0.0)),
                triage_state=TriageState.ACCEPTABLE if "acceptable" in sev.lower() else TriageState.NEEDS_REVIEW,
                geometry_canvas=CanvasGeometry(bbox_px=item.get("bbox")),
                metrics_mm=DefectMetricsMM(
                    length_mm=item.get("length_mm"),
                    height_delta_h_mm=item.get("estimated_depth_mm"),
                ),
                normative_item_verdict=sev,
            )
        )
    nv = payload.get("normative_verdict", {})
    verdict = Verdict.ACCEPT if nv.get("status") == "ACCEPT" else Verdict.REJECT
    return HeimdallAnalysisResult(
        study_id=study_id,
        scan_or_image_id=payload.get("image_id", "unknown.jpg"),
        method=NDTMethod.VIK,
        context=context,
        qa_gate=QAGateResult(applicable_standard="ГОСТ Р ИСО 17637-2014", status=QAGateStatus.PASS),
        calibration=cal,
        detections=detections,
        normative_evaluation=NormativeEvaluation(
            applicable_standards=[nv.get("applicable_standard", "ГОСТ Р ИСО 5817-2021")],
            profile_id=context.enterprise_profile_id,
            verdict=verdict,
            reasons=list(nv.get("reject_reasons", [])),
        ),
        method_specific={"weld_geometry": payload.get("weld_geometry", {})},
    )


def to_legacy_rk_json(result: HeimdallAnalysisResult) -> dict[str, Any]:
    """Преобразует канонический результат РК в формат раздела 9 ТЗ_РК.md."""
    qa_checks = {c.code: c for c in result.qa_gate.checks}
    snr_item = qa_checks.get("SNR_NORMALIZED") or qa_checks.get("SNR_RAW")
    iqi_item = qa_checks.get("IQI_SENSITIVITY")
    defects_payload = []
    for det in result.detections:
        coords: dict[str, Any] = {}
        if det.metrics_mm.x_start is not None:
            coords["x_start"] = det.metrics_mm.x_start
        if det.metrics_mm.x_end is not None:
            coords["x_end"] = det.metrics_mm.x_end
        if det.metrics_mm.x_center is not None:
            coords["x_center"] = det.metrics_mm.x_center
        if det.metrics_mm.length_mm is not None:
            coords["length_mm"] = det.metrics_mm.length_mm
        if det.metrics_mm.diameter_mm is not None:
            coords["diameter_mm"] = det.metrics_mm.diameter_mm
        defects_payload.append(
            {
                "gost_code": int(det.gost_code) if det.gost_code and det.gost_code.isdigit() else det.gost_code,
                "type": det.canonical_class,
                "confidence": round(det.confidence, 4),
                "coords_mm": coords,
                "severity": "CRITICAL" if det.normative_item_verdict == "UNACCEPTABLE" else "ACCEPTABLE",
            }
        )
    summary = result.normative_evaluation.metrics_summary
    return {
        "image_id": result.scan_or_image_id,
        "qa_status": {
            "standard": result.qa_gate.applicable_standard,
            "target_class": result.method_specific.get("target_class", "Class_B"),
            "snr_normalized": snr_item.value if snr_item else None,
            "wire_iqi_detected": iqi_item.value if iqi_item else None,
            "wire_required": iqi_item.required if iqi_item else None,
            "image_acceptable_for_inspection": result.qa_gate.status != QAGateStatus.FAIL,
        },
        "weld_seam_length_mm": result.context.weld_seam_length_mm,
        "defects_found": defects_payload,
        "gost_23055_evaluation": {
            "evaluation_section_length_mm": summary.get("evaluation_window_mm", 100.0),
            "max_pore_area_percentage_on_100mm": summary.get("max_pore_area_pct_100mm", 0.0),
            "assigned_quality_class": result.normative_evaluation.assigned_quality_class,
            "verdict": _verdict_to_legacy_str(result.normative_evaluation.verdict),
            "reject_reasons": result.normative_evaluation.reasons,
        },
    }


def from_legacy_rk_json(
    payload: dict[str, Any],
    context: WeldContext,
    study_id: str = "legacy_rk",
) -> HeimdallAnalysisResult:
    """Импортирует JSON формата раздела 9 ТЗ_РК.md в каноническую модель."""
    qa = payload.get("qa_status", {})
    acceptable = bool(qa.get("image_acceptable_for_inspection", True))
    checks = []
    if qa.get("snr_normalized") is not None:
        checks.append(QACheckItem(code="SNR_NORMALIZED", status=QACheckStatus.PASS, value=qa["snr_normalized"]))
    if qa.get("wire_iqi_detected") is not None:
        checks.append(
            QACheckItem(
                code="IQI_SENSITIVITY",
                status=QACheckStatus.PASS,
                value=qa.get("wire_iqi_detected"),
                required=qa.get("wire_required"),
            )
        )
    detections = []
    for idx, item in enumerate(payload.get("defects_found", []), start=1):
        coords = item.get("coords_mm", {})
        sev = item.get("severity", "ACCEPTABLE")
        detections.append(
            DetectionItem(
                defect_id=f"det_{idx:03d}",
                gost_code=str(item.get("gost_code")) if item.get("gost_code") is not None else None,
                canonical_class=item.get("type", "defect_unspecified"),
                display_name_ru=item.get("type", "Дефект РК"),
                confidence=float(item.get("confidence", 0.0)),
                triage_state=TriageState.AUTO_FLAGGED if sev == "CRITICAL" else TriageState.ACCEPTABLE,
                metrics_mm=DefectMetricsMM(
                    x_start=coords.get("x_start"),
                    x_end=coords.get("x_end"),
                    x_center=coords.get("x_center"),
                    length_mm=coords.get("length_mm"),
                    diameter_mm=coords.get("diameter_mm"),
                    depth_z_mm=coords.get("depth_equivalent_mm"),
                ),
                normative_item_verdict=_GOST_SEVERITY_TO_ITEM_VERDICT.get(sev, "NEEDS_EVALUATION"),
            )
        )
    ev = payload.get("gost_23055_evaluation", {})
    verdict = Verdict.ACCEPT if ev.get("verdict") == "ACCEPT" else Verdict.REJECT
    return HeimdallAnalysisResult(
        study_id=study_id,
        scan_or_image_id=payload.get("image_id", "unknown.tif"),
        method=NDTMethod.RK,
        context=context,
        qa_gate=QAGateResult(
            applicable_standard=qa.get("standard", "ГОСТ ISO 17636-2-2017"),
            status=QAGateStatus.PASS if acceptable else QAGateStatus.FAIL,
            checks=checks,
        ),
        calibration=CalibrationInfo(scale_source="iqi_wire", depth_measurable=False),
        detections=detections,
        normative_evaluation=NormativeEvaluation(
            applicable_standards=["ГОСТ 23055-78"],
            profile_id=context.enterprise_profile_id,
            verdict=verdict,
            assigned_quality_class=ev.get("assigned_quality_class"),
            reasons=list(ev.get("reject_reasons", [])),
            metrics_summary={
                "evaluation_window_mm": ev.get("evaluation_section_length_mm", 100.0),
                "max_pore_area_pct_100mm": ev.get("max_pore_area_percentage_on_100mm", 0.0),
            },
        ),
    )


def to_legacy_uzk_json(result: HeimdallAnalysisResult) -> dict[str, Any]:
    """Преобразует канонический результат УЗК в формат раздела 9 ТЗ_УЗК.md с добавлением y."""
    defects_payload = []
    for det in result.detections:
        defects_payload.append(
            {
                "gost_code": int(det.gost_code) if det.gost_code and det.gost_code.isdigit() else det.gost_code,
                "type": det.canonical_class,
                "zone": det.zone or "Unknown",
                "confidence": round(det.confidence, 4),
                "coordinates_mm": {
                    "x_weld_axis_start": det.metrics_mm.x_start,
                    "x_weld_axis_end": det.metrics_mm.x_end,
                    "y_transverse_offset_mm": det.metrics_mm.y_transverse_offset_mm,
                    "delta_L_length_mm": det.metrics_mm.length_mm,
                    "depth_z_mm": det.metrics_mm.depth_z_mm,
                    "height_delta_h_mm": det.metrics_mm.height_delta_h_mm,
                },
                "acoustic_metrics": {
                    "max_amplitude_db_above_dac": det.metrics_mm.max_amplitude_db_above_dac,
                    "equivalent_area_s_sq_mm": det.metrics_mm.equivalent_area_sq_mm,
                },
                "severity": "CRITICAL" if det.normative_item_verdict == "UNACCEPTABLE" else "ACCEPTABLE",
            }
        )
    return {
        "scan_id": result.scan_or_image_id,
        "weld_parameters": result.method_specific.get(
            "weld_parameters",
            {
                "thickness_t_mm": result.context.wall_thickness_t_mm,
                "bevel_type": result.context.bevel_type,
            },
        ),
        "defects_detected": defects_payload,
        "normative_evaluation": {
            "standard": " / ".join(result.normative_evaluation.applicable_standards),
            "pipeline_category": result.context.pipeline_category,
            "verdict": _verdict_to_legacy_str(result.normative_evaluation.verdict),
            "reasons": result.normative_evaluation.reasons,
        },
    }


def from_legacy_uzk_json(
    payload: dict[str, Any],
    context: WeldContext,
    study_id: str = "legacy_uzk",
) -> HeimdallAnalysisResult:
    """Импортирует JSON формата раздела 9 ТЗ_УЗК.md в каноническую модель."""
    detections = []
    for idx, item in enumerate(payload.get("defects_detected", []), start=1):
        coords = item.get("coordinates_mm", {})
        acoustic = item.get("acoustic_metrics", {})
        sev = item.get("severity", "ACCEPTABLE")
        detections.append(
            DetectionItem(
                defect_id=f"det_{idx:03d}",
                gost_code=str(item.get("gost_code")) if item.get("gost_code") is not None else None,
                canonical_class=item.get("type", "defect_unspecified"),
                display_name_ru=item.get("type", "Дефект УЗК"),
                zone=item.get("zone"),
                confidence=float(item.get("confidence", 0.0)),
                triage_state=TriageState.AUTO_FLAGGED if sev == "CRITICAL" else TriageState.ACCEPTABLE,
                metrics_mm=DefectMetricsMM(
                    x_start=coords.get("x_weld_axis_start"),
                    x_end=coords.get("x_weld_axis_end"),
                    y_transverse_offset_mm=coords.get("y_transverse_offset_mm"),
                    length_mm=coords.get("delta_L_length_mm"),
                    depth_z_mm=coords.get("depth_z_mm"),
                    height_delta_h_mm=coords.get("height_delta_h_mm"),
                    max_amplitude_db_above_dac=acoustic.get("max_amplitude_db_above_dac"),
                    equivalent_area_sq_mm=acoustic.get("equivalent_area_s_sq_mm"),
                ),
                normative_item_verdict=_GOST_SEVERITY_TO_ITEM_VERDICT.get(sev, "NEEDS_EVALUATION"),
            )
        )
    ev = payload.get("normative_evaluation", {})
    verdict = Verdict.ACCEPT if ev.get("verdict") == "ACCEPT" else Verdict.REJECT
    return HeimdallAnalysisResult(
        study_id=study_id,
        scan_or_image_id=payload.get("scan_id", "unknown.nde"),
        method=NDTMethod.UZK,
        context=context,
        qa_gate=QAGateResult(applicable_standard="ГОСТ ISO 13588-2022", status=QAGateStatus.PASS),
        calibration=CalibrationInfo(scale_source="nde_encoder_step", depth_measurable=True),
        detections=detections,
        normative_evaluation=NormativeEvaluation(
            applicable_standards=[ev.get("standard", "ГОСТ Р 55724-2013 / ГОСТ 32569-2013")],
            profile_id=context.enterprise_profile_id,
            verdict=verdict,
            reasons=list(ev.get("reasons", [])),
        ),
        method_specific={"weld_parameters": payload.get("weld_parameters", {})},
    )
