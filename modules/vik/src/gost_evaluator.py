"""Адаптер нормативной оценки ВИК поверх единого NormativeRulesEngine."""

from __future__ import annotations

from heimdall_core.normative import NormativeRulesEngine
from heimdall_core.profiles import EnterpriseProfile
from heimdall_core.schemas import DetectionItem, NormativeEvaluation, WeldContext


def evaluate_vik_gost_5817(
    detections: list[DetectionItem],
    context: WeldContext,
    profile: EnterpriseProfile,
) -> NormativeEvaluation:
    """Оценивает дефекты ВИК по ГОСТ Р ИСО 5817-2021 и профилю предприятия."""
    return NormativeRulesEngine().evaluate_vik(detections, context, profile)
