"""Метрология УЗК по ГОСТ Р 55724-2013 и ГОСТ ISO 10863-2022 (6 дБ длина, TOFD высота)."""

from __future__ import annotations

import numpy as np

from heimdall_core.normative import NormativeRulesEngine
from heimdall_core.profiles import EnterpriseProfile
from heimdall_core.schemas import DetectionItem, NormativeEvaluation, WeldContext


def measure_length_6db_drop(
    c_scan_profile: np.ndarray,
    scan_step_mm: float,
) -> tuple[float, float, float]:
    """Измеряет условную протяжённость ΔL (мм) по уровню спада амплитуды на 6 дБ (0.5 * max)."""
    if c_scan_profile.size == 0:
        return 0.0, 0.0, 0.0
    peak_idx = int(np.argmax(c_scan_profile))
    peak_val = float(c_scan_profile[peak_idx])
    if peak_val <= 0:
        return 0.0, 0.0, 0.0
    threshold = peak_val * 0.5  # -6 dB

    left = peak_idx
    while left > 0 and c_scan_profile[left - 1] >= threshold:
        left -= 1
    right = peak_idx
    while right < c_scan_profile.size - 1 and c_scan_profile[right + 1] >= threshold:
        right += 1

    x_start = left * scan_step_mm
    x_end = (right + 1) * scan_step_mm
    return round(x_start, 2), round(x_end, 2), round(max(scan_step_mm, x_end - x_start), 2)


def measure_tofd_height_delta_h(
    rf_ascan: np.ndarray,
    fs_hz: float,
    sound_velocity_mps: float,
    lateral_wave_idx: int,
    probe_separation_2s_mm: float,
    top_tip_idx: int,
    bottom_tip_idx: int,
) -> tuple[float, bool]:
    """Вычисляет высоту трещины Δh (мм) и проверяет фазовую инверсию между вершинами на TOFD."""
    v_mm_us = sound_velocity_mps * 1e-3
    dt_per_sample_us = 1e6 / fs_hz

    def _depth_from_idx(idx: int) -> float:
        t_us = max(0.0, (idx - lateral_wave_idx) * dt_per_sample_us)
        half_sep = 0.5 * probe_separation_2s_mm
        total_half_path = 0.5 * (probe_separation_2s_mm + t_us * v_mm_us)
        return float(np.sqrt(max(0.0, total_half_path**2 - half_sep**2)))

    z_top = _depth_from_idx(top_tip_idx)
    z_bot = _depth_from_idx(bottom_tip_idx)
    delta_h = round(abs(z_bot - z_top), 3)

    # Проверка фазовой инверсии между пиками верхней и нижней дифрагированных волн
    top_window = rf_ascan[max(0, top_tip_idx - 3) : top_tip_idx + 4]
    bot_window = rf_ascan[max(0, bottom_tip_idx - 3) : bottom_tip_idx + 4]
    top_pol = float(top_window[int(np.argmax(np.abs(top_window)))]) if top_window.size else 0.0
    bot_pol = float(bot_window[int(np.argmax(np.abs(bot_window)))]) if bot_window.size else 0.0
    phase_inverted = (top_pol * bot_pol) < 0
    return delta_h, phase_inverted


def evaluate_uzk_gost(
    detections: list[DetectionItem],
    context: WeldContext,
    profile: EnterpriseProfile,
) -> NormativeEvaluation:
    """Оценивает набор дефектов УЗК через единый нормативный движок."""
    return NormativeRulesEngine().evaluate_uzk(detections, context, profile)
