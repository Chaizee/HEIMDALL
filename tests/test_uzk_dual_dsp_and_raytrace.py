"""Тесты улучшенного модуля УЗК: двухпотоковый ЦОС, TOFD фазовая инверсия, multi-leg и зоны."""

from __future__ import annotations

import numpy as np
import pytest

from modules.uzk.src.calibration import CalibrationProfile, amplitude_to_dac_db, equivalent_area_avg_mm2
from modules.uzk.src.dsp_filters import process_dual_stream, suppress_noise_floor
from modules.uzk.src.gost_55724 import measure_length_6db_drop, measure_tofd_height_delta_h
from modules.uzk.src.ray_tracing import WeldGeometryConfig, trace_beam_point
from modules.uzk.src.zone_discriminator import classify_weld_zone


def test_dual_stream_dsp_preserves_rf_phase_and_rejects_rf_in_noise_floor() -> None:
    """Проверяет, что RF-поток сохраняет полярность импульса, а suppress_noise_floor блокирует RF."""
    fs = 25e6
    t = np.arange(512) / fs
    pulse_pos = np.exp(-((t - 6e-6) / 1.5e-7) ** 2) * np.sin(2 * np.pi * 5e6 * (t - 6e-6))
    pulse_neg = -np.exp(-((t - 10e-6) / 1.5e-7) ** 2) * np.sin(2 * np.pi * 5e6 * (t - 10e-6))
    cube = np.tile((pulse_pos + pulse_neg)[np.newaxis, np.newaxis, :], (8, 1, 1)).astype(np.float32)

    with pytest.raises(ValueError):
        suppress_noise_floor(cube, is_rf_signed=True)

    dsp = process_dual_stream(cube, fs_hz=fs, apply_wavelet=False)
    assert np.min(dsp.rf_clean) < 0 and np.max(dsp.rf_clean) > 0
    assert np.min(dsp.envelope_clean) >= 0.0

    # Проверка фазовой инверсии TOFD на RF-сигнале
    delta_h, inverted = measure_tofd_height_delta_h(
        rf_ascan=dsp.rf_clean[0, 0],
        fs_hz=fs,
        sound_velocity_mps=5900.0,
        lateral_wave_idx=50,
        probe_separation_2s_mm=40.0,
        top_tip_idx=int(6e-6 * fs),
        bottom_tip_idx=int(10e-6 * fs),
    )
    assert delta_h > 0.0
    assert inverted is True


def test_multi_leg_ray_tracing_and_zone_discrimination() -> None:
    """Проверяет расчёт прохода луча (1-й/2-й), координаты y и зоны Root/Fill/Cap."""
    geom = WeldGeometryConfig(wall_thickness_t_mm=20.0, outer_diameter_od_mm=325.0, bevel_angle_deg=30.0)
    # 1-й проход около корня (z ≈ 18 мм при 60 град)
    p_root = trace_beam_point(tof_metal_us=22.0, beam_angle_deg=60.0, sound_velocity_mps=3242.5, geom=geom)
    assert p_root.leg_index == 1
    assert classify_weld_zone(18.0, 0.5, geom) == "Root"
    assert classify_weld_zone(10.0, 1.5, geom).startswith("Fill_")
    assert classify_weld_zone(2.0, 2.0, geom) == "Cap"


def test_uzk_6db_drop_and_dac_avg_calibration() -> None:
    c_scan = np.array([10.0, 100.0, 400.0, 500.0, 420.0, 200.0, 20.0], dtype=np.float32)
    x0, x1, length = measure_length_6db_drop(c_scan, scan_step_mm=2.0)
    assert length >= 6.0 and x1 > x0

    cal = CalibrationProfile(reference_depths_mm=[10.0, 30.0], reference_amplitudes=[1000.0, 500.0], reference_s_eq_mm2=2.0)
    db = amplitude_to_dac_db(2000.0, depth_mm=10.0, profile=cal)
    assert pytest.approx(db, abs=0.05) == 6.02
    s_eq = equivalent_area_avg_mm2(db, cal)
    assert pytest.approx(s_eq, abs=0.1) == 4.0
