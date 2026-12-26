"""Реализация InspectionEngine для модуля РК."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Protocol

from heimdall_core.normative import NormativeRulesEngine
from heimdall_core.profiles import EnterpriseProfile
from heimdall_core.schemas import (
    CalibrationInfo,
    DetectionItem,
    HeimdallAnalysisResult,
    NDTMethod,
    QAGateResult,
    QAGateStatus,
    Verdict,
    WeldContext,
)
from heimdall_core.triage import TriageEngine
from modules.rk.src.detector import RKDetector
from modules.rk.src.image_qa import evaluate_rk_quality_gate
from modules.rk.src.preprocessor import (
    RadiographAsset,
    TilePatch,
    generate_tiles,
    load_radiograph,
    normalize_to_three_window_pseudo_rgb,
)


class TileDetector(Protocol):
    def predict_tiles(
        self, tiles: list[TilePatch], scale_px_per_mm: float | None = None,
    ) -> list[DetectionItem]: ...


class RKEngine:
    """Сквозной движок радиографического контроля за единым интерфейсом InspectionEngine."""

    method = NDTMethod.RK

    def __init__(
        self, weights_path: str | Path | None = None, *, detector: TileDetector | None = None,
    ) -> None:
        self.detector = detector if detector is not None else RKDetector(weights_path=weights_path)
        self.normative = NormativeRulesEngine()
        self.triage = TriageEngine()

    def validate_input(self, asset_path: str, context: WeldContext) -> QAGateResult:
        asset = load_radiograph(asset_path)
        return evaluate_rk_quality_gate(
            image=asset.array,
            bit_depth=asset.bit_depth,
            sr_b_um=asset.sr_b_um,
        )

    def run(
        self,
        asset_path: str,
        context: WeldContext,
        profile: EnterpriseProfile,
        study_id: str = "study_rk",
        progress_cb: Callable[[int, str], None] | None = None,
    ) -> HeimdallAnalysisResult:
        if progress_cb:
            progress_cb(15, "Загрузка 16-бит/8-бит радиограммы")
        asset = load_radiograph(asset_path)
        return self.analyze_asset(asset, Path(asset_path).name, context, profile, study_id, progress_cb)

    def analyze_asset(
        self,
        asset: RadiographAsset,
        image_id: str,
        context: WeldContext,
        profile: EnterpriseProfile,
        study_id: str,
        progress_cb: Callable[[int, str], None] | None = None,
        *,
        demonstration: bool = False,
    ) -> HeimdallAnalysisResult:
        if progress_cb:
            progress_cb(30, "Аудит качества ГОСТ ISO 17636-2")
        qa = evaluate_rk_quality_gate(
            image=asset.array,
            bit_depth=asset.bit_depth,
            sr_b_um=asset.sr_b_um,
            snr_normalized_min=float(profile.rk.qa_gate.get("snr_normalized_min", 70.0)),
            snr_raw_fallback_min=float(profile.rk.qa_gate.get("snr_raw_fallback_min", 35.0)),
        )

        scale_px_per_mm = (1.0 / asset.pixel_spacing_mm) if asset.pixel_spacing_mm else None
        cal = CalibrationInfo(
            scale_px_per_mm=scale_px_per_mm,
            scale_source="diconde_pixel_spacing" if scale_px_per_mm else "uncalibrated_px",
            bit_depth_original=asset.bit_depth,
            depth_measurable=False,
            warnings=[] if asset.bit_depth >= 12 else ["Исходник 8-бит: тонкий радиационный контраст может быть снижен"],
        )

        if qa.status == QAGateStatus.FAIL and not demonstration:
            from heimdall_core.schemas import NormativeEvaluation

            return HeimdallAnalysisResult(
                study_id=study_id,
                scan_or_image_id=image_id,
                method=NDTMethod.RK,
                context=context,
                qa_gate=qa,
                calibration=cal,
                detections=[],
                normative_evaluation=NormativeEvaluation(
                    applicable_standards=[profile.rk.standard],
                    profile_id=profile.profile_id,
                    verdict=Verdict.QA_REJECTED,
                    requires_engineer_review=True,
                    reasons=["Снимок отклонён по качеству экспозиции / эталону чувствительности"],
                ),
            )

        if progress_cb:
            progress_cb(55, "3-оконная нормализация и тайлинг")
        tensor = normalize_to_three_window_pseudo_rgb(asset.array, bit_depth=asset.bit_depth)
        tiles = generate_tiles(tensor)

        if progress_cb:
            progress_cb(80, "Детекция дефектов и оценка по ГОСТ 23055-78")
        detections = self.detector.predict_tiles(tiles, scale_px_per_mm=scale_px_per_mm)
        norm = self.normative.evaluate_rk(detections, context, profile)
        detections, _ = self.triage.apply(detections, norm, profile)
        if progress_cb:
            progress_cb(100, "Завершено")

        return HeimdallAnalysisResult(
            study_id=study_id,
            scan_or_image_id=image_id,
            method=NDTMethod.RK,
            context=context,
            qa_gate=qa,
            calibration=cal,
            detections=detections,
            normative_evaluation=norm,
            method_specific={
                "target_class": profile.rk.qa_gate.get("target_class", "Class_B"),
                "tiles_count": len(tiles),
                **({"demonstration": True} if demonstration else {}),
            },
        )
