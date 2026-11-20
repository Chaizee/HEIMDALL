"""Декларативный нормативный движок оценки по ГОСТ Р ИСО 5817-2021, ГОСТ 23055-78 и ГОСТ Р 55724-2013."""

from __future__ import annotations

import math
from typing import Iterable

from heimdall_core.profiles import EnterpriseProfile, RKQualityClassRules, UZKCategoryRules, VIKLevelRules
from heimdall_core.schemas import (
    DepthMeasurementStatus,
    DetectionItem,
    NDTMethod,
    NormativeEvaluation,
    ReviewDecision,
    Verdict,
    WeldContext,
)


def _active_detections(detections: Iterable[DetectionItem]) -> list[DetectionItem]:
    """Исключает участки, отклонённые инженером как ложные срабатывания."""
    return [d for d in detections if d.review_decision != ReviewDecision.REJECTED_FP]


def _check_limit(value: float, limit: float, margin_ratio: float) -> tuple[bool, bool]:
    """Проверяет превышение допуска и попадание в пограничную зону (1 - margin_ratio)..1."""
    if limit <= 0:
        return value > 0, False
    exceeded = value > limit
    borderline = (not exceeded) and (value >= limit * (1.0 - margin_ratio))
    return exceeded, borderline


def _resolve_gost_code(det: DetectionItem) -> str:
    if det.gost_code:
        return str(det.gost_code)
    mapping = {
        "crack": "100",
        "crater_crack": "1004",
        "lack_of_fusion": "401",
        "root_lack_of_penetration": "4021",
        "lack_of_penetration": "402",
        "gas_pore": "2011",
        "porosity": "2013",
        "slag_inclusion": "3012",
        "tungsten_inclusion": "302",
        "undercut": "5011",
        "excess_weld": "502",
        "overlap": "506",
        "misalignment": "507",
        "burn_through": "510",
        "crater": "2024",
        "spatter": "602",
    }
    return mapping.get(det.canonical_class, "")


def _vik_misalignment_limit(t_mm: float, rules: VIKLevelRules) -> float:
    cfg = rules.misalignment_507
    if t_mm <= cfg["thin_sheet_threshold_mm"]:
        return cfg["thin_base_mm"] + cfg["thin_ratio_t"] * t_mm
    return min(cfg["ratio_t"] * t_mm, cfg["max_mm"])


def _evaluate_vik_item(
    det: DetectionItem,
    context: WeldContext,
    rules: VIKLevelRules,
    margin: float,
    require_manual_depth_for_2d: bool,
) -> tuple[str, bool, str | None]:
    """Оценивает один дефект ВИК. Возвращает (item_verdict, needs_review, reason)."""
    code = _resolve_gost_code(det)
    t_mm = context.wall_thickness_t_mm
    b_mm = context.weld_width_mm or max(8.0, t_mm * 1.2)
    h_mm = det.metrics_mm.height_delta_h_mm

    if code in rules.zero_tolerance_codes:
        det.normative_item_verdict = "UNACCEPTABLE"
        return "UNACCEPTABLE", False, f"Дефект {code} ({det.display_name_ru}): не допускается на уровне {context.target_quality_level}"

    depth_needed_codes = {"501", "5011", "5012", "502", "507", "2024"}
    if code in depth_needed_codes and h_mm is None:
        if require_manual_depth_for_2d or det.metrics_mm.depth_status == DepthMeasurementStatus.REQUIRES_MANUAL_USHS3_INPUT:
            det.normative_item_verdict = "NEEDS_MANUAL_MEASUREMENT"
            return "NEEDS_MANUAL_MEASUREMENT", True, f"Дефект {code} ({det.display_name_ru}): требуется замер глубины/высоты шаблоном УШС-3"

    if code in {"501", "5011", "5012"} and h_mm is not None:
        limit = min(rules.undercut_501["depth_ratio_t"] * t_mm, rules.undercut_501["depth_max_mm"])
        exceeded, borderline = _check_limit(h_mm, limit, margin)
        if exceeded:
            det.normative_item_verdict = "UNACCEPTABLE"
            return "UNACCEPTABLE", False, f"Дефект {code}: глубина {h_mm:.2f} мм превышает допуск {limit:.2f} мм"
        det.normative_item_verdict = "BORDERLINE" if borderline else "ACCEPTABLE"
        return det.normative_item_verdict, borderline, (
            f"Дефект {code}: глубина {h_mm:.2f} мм близка к пределу {limit:.2f} мм" if borderline else None
        )

    if code == "502" and h_mm is not None:
        limit = min(rules.excess_weld_502["base_mm"] + rules.excess_weld_502["width_ratio_b"] * b_mm, rules.excess_weld_502["max_mm"])
        exceeded, borderline = _check_limit(h_mm, limit, margin)
        if exceeded:
            det.normative_item_verdict = "UNACCEPTABLE"
            return "UNACCEPTABLE", False, f"Дефект 502: превышение выпуклости {h_mm:.2f} мм > {limit:.2f} мм"
        det.normative_item_verdict = "BORDERLINE" if borderline else "ACCEPTABLE"
        return det.normative_item_verdict, borderline, None

    if code == "507" and h_mm is not None:
        limit = _vik_misalignment_limit(t_mm, rules)
        exceeded, borderline = _check_limit(h_mm, limit, margin)
        if exceeded:
            det.normative_item_verdict = "UNACCEPTABLE"
            return "UNACCEPTABLE", False, f"Дефект 507: смещение кромок {h_mm:.2f} мм > {limit:.2f} мм"
        det.normative_item_verdict = "BORDERLINE" if borderline else "ACCEPTABLE"
        return det.normative_item_verdict, borderline, None

    if code == "2024" and h_mm is not None:
        limit = rules.crater_2024["depth_ratio_t"] * t_mm
        exceeded, borderline = _check_limit(h_mm, limit, margin)
        if exceeded:
            det.normative_item_verdict = "UNACCEPTABLE"
            return "UNACCEPTABLE", False, f"Дефект 2024: глубина кратера {h_mm:.2f} мм > {limit:.2f} мм"
        det.normative_item_verdict = "BORDERLINE" if borderline else "ACCEPTABLE"
        return det.normative_item_verdict, borderline, None

    if det.requires_hitl_disambiguation or not code:
        det.normative_item_verdict = "NEEDS_EVALUATION"
        return "NEEDS_EVALUATION", True, f"Участок {det.defect_id} ({det.display_name_ru}): требуется уточнение типа"

    det.normative_item_verdict = "ACCEPTABLE"
    return "ACCEPTABLE", False, None


def _rk_pore_projection_area_mm2(det: DetectionItem) -> float:
    d = det.metrics_mm.diameter_mm
    if d is not None and d > 0:
        return math.pi * (d / 2.0) ** 2
    length = det.metrics_mm.length_mm or 0.0
    width = det.metrics_mm.width_mm or min(length, 1.0)
    return max(0.0, length * width)


def _rk_defect_interval(det: DetectionItem) -> tuple[float, float]:
    if det.metrics_mm.x_start is not None and det.metrics_mm.x_end is not None:
        return min(det.metrics_mm.x_start, det.metrics_mm.x_end), max(det.metrics_mm.x_start, det.metrics_mm.x_end)
    center = det.metrics_mm.x_center if det.metrics_mm.x_center is not None else 0.0
    half = (det.metrics_mm.diameter_mm or det.metrics_mm.length_mm or 1.0) / 2.0
    return center - half, center + half


def _detect_pore_chains(pores: list[DetectionItem], factor_d: float) -> list[tuple[str, str, float]]:
    """Находит пары пор с расстоянием между краями < factor_d * max(d1, d2) по ТЗ_РК.md."""
    if len(pores) < 2:
        return []
    ordered = sorted(pores, key=lambda item: _rk_defect_interval(item)[0])
    chains: list[tuple[str, str, float]] = []
    for i in range(len(ordered) - 1):
        a, b = ordered[i], ordered[i + 1]
        _, a_end = _rk_defect_interval(a)
        b_start, _ = _rk_defect_interval(b)
        gap = max(0.0, b_start - a_end)
        d_max = max(a.metrics_mm.diameter_mm or 0.0, b.metrics_mm.diameter_mm or 0.0)
        if d_max > 0 and gap < factor_d * d_max:
            chains.append((a.defect_id, b.defect_id, gap))
    return chains


def _max_area_pct_in_sliding_window(
    items: list[DetectionItem],
    window_mm: float,
    seam_ref_width_mm: float,
) -> float:
    """Рассчитывает максимальный процент площади проекций дефектов в скользящем окне 100 мм."""
    if not items or window_mm <= 0 or seam_ref_width_mm <= 0:
        return 0.0
    intervals = [(*_rk_defect_interval(det), _rk_pore_projection_area_mm2(det)) for det in items]
    starts = sorted({iv[0] for iv in intervals} | {max(0.0, iv[1] - window_mm) for iv in intervals})
    ref_area = window_mm * seam_ref_width_mm
    max_area = 0.0
    for win_start in starts:
        win_end = win_start + window_mm
        total = 0.0
        for s, e, area in intervals:
            if e <= win_start or s >= win_end:
                continue
            span = max(e - s, 1e-6)
            overlap = min(e, win_end) - max(s, win_start)
            total += area * max(0.0, min(1.0, overlap / span))
        max_area = max(max_area, total)
    return (max_area / ref_area) * 100.0


def _fits_rk_class(
    detections: list[DetectionItem],
    context: WeldContext,
    class_rules: RKQualityClassRules,
    max_area_pct: float,
) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    s_mm = context.wall_thickness_t_mm
    for det in detections:
        code = _resolve_gost_code(det)
        if code in class_rules.zero_tolerance_codes:
            reasons.append(f"Дефект {code} ({det.display_name_ru}) не допускается в выбранном классе")
            continue
        if code in {"401", "402", "4021"}:
            max_lop = class_rules.lop_allowed_max_ratio_s * s_mm
            length = det.metrics_mm.length_mm or 0.0
            if length > max_lop:
                reasons.append(f"Дефект {code}: длина {length:.1f} мм превышает допуск {max_lop:.1f} мм")
        if code in {"2011", "2013", "2014"}:
            d_limit = min(class_rules.max_pore_diameter_ratio_s * s_mm, class_rules.max_pore_diameter_abs_mm)
            d_val = det.metrics_mm.diameter_mm or 0.0
            if d_val > d_limit:
                reasons.append(f"Дефект {code}: диаметр поры {d_val:.2f} мм > {d_limit:.2f} мм")
        if code in {"2015", "2016", "301", "3011", "3012"}:
            l_val = det.metrics_mm.length_mm or 0.0
            if l_val > class_rules.max_inclusion_length_mm:
                reasons.append(f"Дефект {code}: длина включения {l_val:.1f} мм > {class_rules.max_inclusion_length_mm:.1f} мм")
    if max_area_pct > class_rules.max_area_pct_100mm:
        reasons.append(f"Площадь пор/включений на 100 мм ({max_area_pct:.2f}%) > {class_rules.max_area_pct_100mm:.2f}%")
    return len(reasons) == 0, reasons


def _uzk_max_s_eq(t_mm: float, rules: UZKCategoryRules) -> float:
    for row in sorted(rules.max_equivalent_area_sq_mm_by_thickness, key=lambda r: r["t_max_mm"]):
        if t_mm <= row["t_max_mm"]:
            return row["s_eq_mm2"]
    return 5.0


class NormativeRulesEngine:
    """Единый движок нормативной оценки сварных соединений для ВИК, РК и УЗК."""

    def evaluate(
        self,
        method: NDTMethod,
        detections: list[DetectionItem],
        context: WeldContext,
        profile: EnterpriseProfile,
    ) -> NormativeEvaluation:
        if method == NDTMethod.VIK:
            return self.evaluate_vik(detections, context, profile)
        if method == NDTMethod.RK:
            return self.evaluate_rk(detections, context, profile)
        return self.evaluate_uzk(detections, context, profile)

    def evaluate_vik(
        self,
        detections: list[DetectionItem],
        context: WeldContext,
        profile: EnterpriseProfile,
    ) -> NormativeEvaluation:
        level = context.target_quality_level.upper()
        rules = profile.vik.rules_by_level.get(level) or profile.vik.rules_by_level[profile.vik.default_quality_level]
        margin = profile.triage.borderline_margin_ratio

        active = _active_detections(detections)
        reasons: list[str] = []
        has_reject = False
        needs_review = False

        for det in active:
            item_verdict, item_review, reason = _evaluate_vik_item(
                det,
                context,
                rules,
                margin,
                profile.vik.require_manual_depth_for_2d,
            )
            if item_verdict == "UNACCEPTABLE":
                has_reject = True
            if item_review:
                needs_review = True
            if reason:
                reasons.append(reason)

        verdict = Verdict.REJECT if has_reject else (Verdict.RECONTROL if needs_review else Verdict.ACCEPT)
        return NormativeEvaluation(
            applicable_standards=[profile.vik.standard],
            profile_id=profile.profile_id,
            verdict=verdict,
            requires_engineer_review=needs_review,
            reasons=reasons,
            metrics_summary={"target_level": level, "active_defects": len(active)},
        )

    def evaluate_rk(
        self,
        detections: list[DetectionItem],
        context: WeldContext,
        profile: EnterpriseProfile,
    ) -> NormativeEvaluation:
        active = _active_detections(detections)
        target_cls = context.target_quality_class or profile.rk.default_quality_class
        win_mm = profile.rk.evaluation_window_mm
        seam_ref_width = context.weld_width_mm or max(10.0, context.wall_thickness_t_mm)

        pores = [d for d in active if _resolve_gost_code(d) in {"2011", "2013", "2014"}]
        area_items = [d for d in active if _resolve_gost_code(d) in {"2011", "2013", "2014", "2015", "2016", "301", "3011", "3012"}]
        chains = _detect_pore_chains(pores, profile.rk.chain_distance_factor_d)
        max_area_pct = _max_area_pct_in_sliding_window(area_items, win_mm, seam_ref_width)

        # Определяем минимальный (наиболее строгий) класс 1..7, которому удовлетворяет шов
        assigned_class: int | None = None
        for cls_num in sorted(profile.rk.classes):
            fits, _ = _fits_rk_class(active, context, profile.rk.classes[cls_num], max_area_pct)
            if fits:
                assigned_class = cls_num
                break

        target_rules = profile.rk.classes[target_cls]
        fits_target, target_reasons = _fits_rk_class(active, context, target_rules, max_area_pct)

        needs_review = any(d.requires_hitl_disambiguation for d in active)
        margin = profile.triage.borderline_margin_ratio
        if fits_target and max_area_pct >= target_rules.max_area_pct_100mm * (1.0 - margin) and target_rules.max_area_pct_100mm > 0:
            needs_review = True
            target_reasons.append("Суммарная площадь дефектов близка к границе допуска на 100 мм")

        for det in active:
            code = _resolve_gost_code(det)
            if code in target_rules.zero_tolerance_codes:
                det.normative_item_verdict = "UNACCEPTABLE"
            elif det.requires_hitl_disambiguation:
                det.normative_item_verdict = "NEEDS_EVALUATION"
            else:
                fits_single, _ = _fits_rk_class([det], context, target_rules, 0.0)
                det.normative_item_verdict = "ACCEPTABLE" if fits_single else "UNACCEPTABLE"

        verdict = Verdict.ACCEPT if fits_target and not needs_review else (Verdict.RECONTROL if fits_target else Verdict.REJECT)
        return NormativeEvaluation(
            applicable_standards=[profile.rk.standard],
            profile_id=profile.profile_id,
            verdict=verdict,
            assigned_quality_class=assigned_class,
            requires_engineer_review=needs_review,
            reasons=target_reasons,
            metrics_summary={
                "evaluation_window_mm": win_mm,
                "max_pore_area_pct_100mm": round(max_area_pct, 3),
                "pore_chains_detected": len(chains),
                "target_quality_class": target_cls,
            },
        )

    def evaluate_uzk(
        self,
        detections: list[DetectionItem],
        context: WeldContext,
        profile: EnterpriseProfile,
    ) -> NormativeEvaluation:
        cat = context.pipeline_category or profile.uzk.default_pipeline_category
        rules = profile.uzk.categories.get(cat) or profile.uzk.categories[profile.uzk.default_pipeline_category]
        s_eq_limit = _uzk_max_s_eq(context.wall_thickness_t_mm, rules)
        margin = profile.triage.borderline_margin_ratio

        active = _active_detections(detections)
        reasons: list[str] = []
        has_reject = False
        needs_review = False

        for det in active:
            code = _resolve_gost_code(det)
            item_reject = False
            item_review = False

            if code in rules.zero_tolerance_codes:
                item_reject = True
                reasons.append(f"Дефект {code} ({det.display_name_ru}) в зоне {det.zone or 'N/A'}: не допускается для {cat}")

            dac_db = det.metrics_mm.max_amplitude_db_above_dac
            if dac_db is not None:
                if dac_db > rules.max_dac_exceed_db:
                    item_reject = True
                    reasons.append(f"Дефект {code}: амплитуда +{dac_db:.1f} дБ превышает браковочный уровень")
                elif dac_db >= rules.max_dac_exceed_db - 1.5:
                    item_review = True

            s_eq = det.metrics_mm.equivalent_area_sq_mm
            if s_eq is not None:
                exceeded, borderline = _check_limit(s_eq, s_eq_limit, margin)
                if exceeded:
                    item_reject = True
                    reasons.append(f"Дефект {code}: S_экв={s_eq:.2f} мм2 превышает норму {s_eq_limit:.2f} мм2")
                elif borderline:
                    item_review = True

            length = det.metrics_mm.length_mm
            if code in {"301", "3012"} and length is not None:
                exceeded, borderline = _check_limit(length, rules.max_slag_length_mm, margin)
                if exceeded:
                    item_reject = True
                    reasons.append(f"Дефект {code}: длина {length:.1f} мм > {rules.max_slag_length_mm:.1f} мм")
                elif borderline:
                    item_review = True

            if code == "401" and rules.max_lof_length_mm is not None and length is not None:
                exceeded, borderline = _check_limit(length, rules.max_lof_length_mm, margin)
                if exceeded:
                    item_reject = True
                    reasons.append(f"Дефект 401: длина несплавления {length:.1f} мм > {rules.max_lof_length_mm:.1f} мм")
                elif borderline:
                    item_review = True

            det.normative_item_verdict = (
                "UNACCEPTABLE" if item_reject else ("BORDERLINE" if item_review else "ACCEPTABLE")
            )
            has_reject = has_reject or item_reject
            needs_review = needs_review or item_review

        verdict = Verdict.REJECT if has_reject else (Verdict.RECONTROL if needs_review else Verdict.ACCEPT)
        return NormativeEvaluation(
            applicable_standards=[profile.uzk.standard],
            profile_id=profile.profile_id,
            verdict=verdict,
            requires_engineer_review=needs_review,
            reasons=reasons,
            metrics_summary={
                "pipeline_category": cat,
                "max_s_eq_limit_sq_mm": s_eq_limit,
                "active_defects": len(active),
            },
        )
