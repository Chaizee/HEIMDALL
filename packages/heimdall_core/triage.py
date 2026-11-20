"""Калибровка уверенности и трёхзонный движок маршрутизации HITL (TriageEngine)."""

from __future__ import annotations

import math

from heimdall_core.profiles import EnterpriseProfile
from heimdall_core.schemas import (
    DefectSuperclass,
    DepthMeasurementStatus,
    DetectionItem,
    NormativeEvaluation,
    ReviewDecision,
    StudyStatus,
    TriageState,
)

_CRITICAL_CLASSES = {
    "crack",
    "crater_crack",
    "lack_of_fusion",
    "root_lack_of_penetration",
    "lack_of_penetration",
    "burn_through",
    "lop_or_underfill",
}


def apply_temperature_scaling(confidence: float, temperature: float) -> float:
    """Калибрует вероятность через температурное масштабирование логита."""
    if abs(temperature - 1.0) < 1e-6:
        return confidence
    eps = 1e-6
    p = min(max(confidence, eps), 1.0 - eps)
    logit = math.log(p / (1.0 - p))
    scaled = 1.0 / (1.0 + math.exp(-logit / temperature))
    return round(scaled, 4)


class TriageEngine:
    """Маршрутизирует обнаруженные объекты между авто-флагом, ручной проверкой и нормой."""

    def apply(
        self,
        detections: list[DetectionItem],
        normative: NormativeEvaluation,
        profile: EnterpriseProfile,
    ) -> tuple[list[DetectionItem], StudyStatus]:
        """Обновляет triage_state каждого показания и определяет статус исследования."""
        cfg = profile.triage
        any_needs_review = normative.requires_engineer_review

        for det in detections:
            cal_conf = apply_temperature_scaling(det.confidence, cfg.temperature)
            det.calibrated_confidence = cal_conf

            if det.review_decision in {ReviewDecision.CONFIRMED, ReviewDecision.REJECTED_FP, ReviewDecision.MODIFIED}:
                det.triage_state = (
                    TriageState.ACCEPTABLE
                    if det.review_decision == ReviewDecision.REJECTED_FP or det.normative_item_verdict == "ACCEPTABLE"
                    else TriageState.AUTO_FLAGGED
                )
                continue

            reasons: list[str] = []
            is_critical = (
                det.superclass == DefectSuperclass.PLANAR_CRITICAL
                or det.canonical_class in _CRITICAL_CLASSES
                or str(det.gost_code) in {"100", "1001", "1004", "401", "402", "4021", "510"}
            )
            low_thr = cfg.critical_low_confidence if is_critical else cfg.standard_low_confidence
            high_thr = cfg.critical_high_confidence if is_critical else cfg.standard_high_confidence

            if det.requires_hitl_disambiguation:
                reasons.append("Класс требует уточнения инженером")
            if det.metrics_mm.depth_status == DepthMeasurementStatus.REQUIRES_MANUAL_USHS3_INPUT:
                reasons.append("В 2D-режиме ВИК требуется ввод глубины/высоты с УШС-3")
            if det.normative_item_verdict in {"BORDERLINE", "NEEDS_MANUAL_MEASUREMENT", "NEEDS_EVALUATION"}:
                reasons.append("Пограничное или неполное измерение относительно допуска ГОСТ")
            if low_thr <= cal_conf < high_thr:
                reasons.append(f"Калиброванная уверенность {cal_conf:.2f} в зоне ручной проверки")

            if reasons:
                det.triage_state = TriageState.NEEDS_REVIEW
                det.triage_reasons = reasons
                any_needs_review = True
            elif det.normative_item_verdict == "UNACCEPTABLE" and cal_conf >= high_thr:
                det.triage_state = TriageState.AUTO_FLAGGED
            elif cal_conf < low_thr and not is_critical:
                det.triage_state = TriageState.ACCEPTABLE
            else:
                det.triage_state = (
                    TriageState.AUTO_FLAGGED
                    if det.normative_item_verdict == "UNACCEPTABLE"
                    else TriageState.ACCEPTABLE
                )

        if any_needs_review:
            normative.requires_engineer_review = True
            return detections, StudyStatus.NEEDS_REVIEW
        return detections, StudyStatus.READY_FOR_REPORT
