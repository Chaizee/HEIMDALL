"""Адаптер оценки РК по ГОСТ 23055-78 поверх единого NormativeRulesEngine."""

from __future__ import annotations

from heimdall_core.normative import NormativeRulesEngine
from heimdall_core.profiles import EnterpriseProfile
from heimdall_core.schemas import DetectionItem, NormativeEvaluation, WeldContext


def evaluate_rk_gost_23055(
    detections: list[DetectionItem],
    context: WeldContext,
    profile: EnterpriseProfile,
) -> NormativeEvaluation:
    """Выполняет нормативную оценку по скользящему окну 100 мм и классам 1–7 ГОСТ 23055-78."""
    return NormativeRulesEngine().evaluate_rk(detections, context, profile)
