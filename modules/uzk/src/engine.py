"""Реализация InspectionEngine для модуля УЗК."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from heimdall_core.normative import NormativeRulesEngine
from heimdall_core.profiles import EnterpriseProfile
from heimdall_core.schemas import (
    CalibrationInfo,
    HeimdallAnalysisResult,
    NDTMethod,
    QACheckItem,
    QACheckStatus,
    QAGateResult,
    QAGateStatus,
    WeldContext,
)
from heimdall_core.triage import TriageEngine
from modules.uzk.src.calibration import CalibrationProfile
from modules.uzk.src.detector import UZKDetector
from modules.uzk.src.dsp_filters import process_dual_stream
from modules.uzk.src.parser import load_ut_cube
from modules.uzk.src.ray_tracing import WeldGeometryConfig


class UZKEngine:
    """Движок автоматизированного УЗК (PAUT / TOFD) за интерфейсом InspectionEngine."""

    method = NDTMethod.UZK

    def __init__(self, weights_path: str | Path | None = None) -> None:
        self.detector = UZKDetector(weights_path=weights_path)
        self.normative = NormativeRulesEngine()
        self.triage = TriageEngine()

    def validate_input(self, asset_path: str, context: WeldContext) -> QAGateResult:
        cube = load_ut_cube(asset_path)
        max_step = 1.0 if context.wall_thickness_t_mm <= 10.0 else 2.0
        step_ok = cube.setup.scan_step_mm <= max_step
        checks = [
            QACheckItem(
                code="SCAN_STEP_ISO_13588",
                status=QACheckStatus.PASS if step_ok else QACheckStatus.FAIL,
                value=cube.setup.scan_step_mm,
                required=max_step,
                detail="Шаг сканирования по ГОСТ ISO 13588-2022",
            ),
            QACheckItem(
                code="RF_PHASE_AVAILABLE",
                status=QACheckStatus.PASS if cube.is_rf_signed else QACheckStatus.WARN,
                value=cube.is_rf_signed,
                detail="Наличие знакопеременного RF-сигнала",
            ),
        ]
        return QAGateResult(
            applicable_standard="ГОСТ ISO 13588-2022",
            status=QAGateStatus.PASS if step_ok else QAGateStatus.FAIL,
            checks=checks,
        )

    def run(
        self,
        asset_path: str,
        context: WeldContext,
        profile: EnterpriseProfile,
        study_id: str = "study_uzk",
        progress_cb: Callable[[int, str], None] | None = None,
    ) -> HeimdallAnalysisResult:
        if progress_cb:
            progress_cb(15, "Загрузка 3D-массива УЗК")
        cube = load_ut_cube(asset_path)
        qa = self.validate_input(asset_path, context)

        if progress_cb:
            progress_cb(45, "Двухпотоковая ЦОС (RF + Envelope)")
        dsp = process_dual_stream(cube.data, fs_hz=cube.setup.effective_sample_rate_hz)

        if progress_cb:
            progress_cb(75, "Трассировка лучей и зональная дискриминация")
        geom = WeldGeometryConfig(
            wall_thickness_t_mm=context.wall_thickness_t_mm,
            outer_diameter_od_mm=context.pipe_diameter_od_mm,
            bevel_type=context.bevel_type,
        )
        detections = self.detector.detect_from_dsp(cube, dsp, geom, CalibrationProfile())

        norm = self.normative.evaluate_uzk(detections, context, profile)
        detections, _ = self.triage.apply(detections, norm, profile)
        if progress_cb:
            progress_cb(100, "Завершено")

        return HeimdallAnalysisResult(
            study_id=study_id,
            scan_or_image_id=Path(asset_path).name,
            method=NDTMethod.UZK,
            context=context,
            qa_gate=qa,
            calibration=CalibrationInfo(
                scale_source="nde_encoder_step",
                depth_measurable=True,
            ),
            detections=detections,
            normative_evaluation=norm,
            method_specific={
                "weld_parameters": {
                    "thickness_t_mm": context.wall_thickness_t_mm,
                    "bevel_type": context.bevel_type,
                    "sound_velocity_mps": cube.setup.sound_velocity_mps,
                    "angles_deg": cube.setup.angles_deg,
                }
            },
        )
