"""Калибровка УЗК: TCG, кривые DAC и пересчёт эквивалентной площади S_экв по АРД (AVG)."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class CalibrationProfile:
    """Калибровочная кривая СОП/DAC/АРД и поправка затухания."""

    reference_depths_mm: list[float] = field(default_factory=lambda: [10.0, 25.0, 50.0])
    reference_amplitudes: list[float] = field(default_factory=lambda: [4000.0, 2800.0, 1800.0])
    reference_s_eq_mm2: float = 2.0
    transfer_correction_db: float = 0.0

    def dac_amplitude_at_depth(self, depth_mm: np.ndarray | float) -> np.ndarray | float:
        """Интерполирует опорную амплитуду DAC для заданной глубины/пути по лучу."""
        return np.interp(depth_mm, self.reference_depths_mm, self.reference_amplitudes)


def apply_tcg(envelope: np.ndarray, depth_axis_mm: np.ndarray, profile: CalibrationProfile) -> np.ndarray:
    """Компенсирует затухание ультразвука с глубиной (Time-Corrected Gain)."""
    dac_curve = profile.dac_amplitude_at_depth(depth_axis_mm)
    ref0 = max(float(profile.reference_amplitudes[0]), 1e-6)
    gain = ref0 / np.maximum(dac_curve, 1e-6)
    return (envelope * gain.reshape((1,) * (envelope.ndim - 1) + (-1,))).astype(np.float32)


def amplitude_to_dac_db(
    amplitude: float,
    depth_mm: float,
    profile: CalibrationProfile,
) -> float:
    """Переводит измеренную амплитуду в дБ относительно кривой DAC."""
    ref_amp = max(float(profile.dac_amplitude_at_depth(depth_mm)), 1e-6)
    amp = max(float(amplitude), 1e-6)
    return 20.0 * float(np.log10(amp / ref_amp)) + profile.transfer_correction_db


def equivalent_area_avg_mm2(
    db_above_dac: float,
    profile: CalibrationProfile,
) -> float:
    """Рассчитывает эквивалентную площадь S_экв (мм2) в дальней зоне по АРД-соотношению."""
    # В дальней зоне амплитуда плоского диска пропорциональна его площади: delta_dB = 20*log10(S_eq / S_ref)
    ratio = 10.0 ** (db_above_dac / 20.0)
    return round(max(0.01, profile.reference_s_eq_mm2 * ratio), 3)
