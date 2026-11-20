"""Реализация InspectionEngine для модуля ВИК."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image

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
    VIKCaptureMode,
    WeldContext,
)
from heimdall_core.triage import TriageEngine
from modules.vik.src.detector import VIKDetector
from modules.vik.src.metrology import apply_vik_metrology, measure_seam_width_sections


class VIKEngine:
    """Движок визуального и измерительного контроля за единым интерфейсом InspectionEngine."""

    method = NDTMethod.VIK

    def __init__(
        self,
        weights_path: str | Path | None = None,
        scale_px_per_mm: float | None = None,
        capture_mode: VIKCaptureMode = VIKCaptureMode.MODE_2D_RGB,
    ) -> None:
        self.detector = VIKDetector(weights_path=weights_path)
        self.scale_px_per_mm = scale_px_per_mm
        self.capture_mode = capture_mode
        self.normative = NormativeRulesEngine()
        self.triage = TriageEngine()

    def validate_input(self, asset_path: str, context: WeldContext) -> QAGateResult:
        with Image.open(asset_path) as img:
            arr = np.asarray(img.convert("L"))
        mean_luma = float(np.mean(arr))
        # Проверка экспозиции и резкости (градиент Лапласа)
        lap = np.abs(np.diff(arr.astype(np.float32), n=2, axis=0)).mean()
        luma_ok = 35.0 <= mean_luma <= 235.0
        sharp_ok = lap >= 2.0
        checks = [
            QACheckItem(
                code="ILLUMINATION_PROXY",
                status=QACheckStatus.PASS if luma_ok else QACheckStatus.WARN,
                value=round(mean_luma, 1),
                detail="Яркость кадра (ГОСТ Р ИСО 17637-2014)",
            ),
            QACheckItem(
                code="SHARPNESS",
                status=QACheckStatus.PASS if sharp_ok else QACheckStatus.FAIL,
                value=round(float(lap), 2),
                detail="Резкость поверхности шва",
            ),
            QACheckItem(
                code="DEPTH_CAPABILITY",
                status=QACheckStatus.PASS if self.capture_mode == VIKCaptureMode.MODE_3D_PROFILE else QACheckStatus.WARN,
                value=self.capture_mode.value,
                detail="2D-фото требует ручного замера глубины УШС-3 при наличии подреза/смещения",
            ),
        ]
        status = QAGateStatus.FAIL if not sharp_ok else (QAGateStatus.NEEDS_CONFIRMATION if not luma_ok else QAGateStatus.PASS)
        return QAGateResult(applicable_standard="ГОСТ Р ИСО 17637-2014", status=status, checks=checks)

    def run(
        self,
        asset_path: str,
        context: WeldContext,
        profile: EnterpriseProfile,
        study_id: str = "study_vik",
        progress_cb: Callable[[int, str], None] | None = None,
    ) -> HeimdallAnalysisResult:
        if progress_cb:
            progress_cb(20, "Проверка резкости и калибровки ВИК")
        qa = self.validate_input(asset_path, context)
        with Image.open(asset_path) as img:
            rgb = np.asarray(img.convert("RGB"))

        if progress_cb:
            progress_cb(60, "Сегментация шва и поверхностных дефектов")
        seam_mask, detections = self.detector.predict(rgb)
        scale = self.scale_px_per_mm or 10.0
        mean_width, width_sections = measure_seam_width_sections(seam_mask, scale_px_per_mm=scale)
        if mean_width > 0 and context.weld_width_mm is None:
            context.weld_width_mm = mean_width

        detections = apply_vik_metrology(detections, capture_mode=self.capture_mode, scale_px_per_mm=scale)
        norm = self.normative.evaluate_vik(detections, context, profile)
        detections, _ = self.triage.apply(detections, norm, profile)
        if progress_cb:
            progress_cb(100, "Завершено")

        return HeimdallAnalysisResult(
            study_id=study_id,
            scan_or_image_id=Path(asset_path).name,
            method=NDTMethod.VIK,
            context=context,
            qa_gate=qa,
            calibration=CalibrationInfo(
                scale_px_per_mm=self.scale_px_per_mm,
                scale_source="aruco_or_manual" if self.scale_px_per_mm else "fallback_nominal",
                bit_depth_original=8,
                depth_measurable=(self.capture_mode == VIKCaptureMode.MODE_3D_PROFILE),
            ),
            detections=detections,
            normative_evaluation=norm,
            method_specific={
                "capture_mode": self.capture_mode.value,
                "weld_geometry": {
                    "seam_width_mean_mm": mean_width,
                    "seam_width_sections_mm": width_sections,
                },
            },
        )
