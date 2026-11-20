"""Двухпотоковая ЦОС (Dual-Stream DSP) для УЗК: сохранение фазы RF и очистка огибающей."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class DualStreamDSPResult:
    """Результат двухпотоковой фильтрации: фазосохраняющий RF и чистая огибающая."""

    rf_clean: np.ndarray
    envelope_clean: np.ndarray


def bandpass_butterworth_rf(
    signal: np.ndarray,
    fs_hz: float,
    lowcut_hz: float = 1.5e6,
    highcut_hz: float = 9.0e6,
    order: int = 4,
    axis: int = -1,
) -> np.ndarray:
    """Нуль-фазовая полосовая фильтрация Баттерворта без искажения полярности RF."""
    nyq = 0.5 * fs_hz
    low = max(1e-4, min(lowcut_hz / nyq, 0.95))
    high = max(low + 1e-3, min(highcut_hz / nyq, 0.99))
    try:
        from scipy.signal import butter, sosfiltfilt  # type: ignore

        sos = butter(order, [low, high], btype="bandpass", output="sos")
        return sosfiltfilt(sos, signal, axis=axis).astype(np.float32)
    except ImportError:
        # Запасной FFT-фильтр с сохранением фазы при отсутствии scipy
        freqs = np.fft.rfftfreq(signal.shape[axis], d=1.0 / fs_hz)
        spectrum = np.fft.rfft(signal, axis=axis)
        mask = (freqs >= lowcut_hz) & (freqs <= highcut_hz)
        shape = [1] * signal.ndim
        shape[axis] = mask.shape[0]
        filtered = np.fft.irfft(spectrum * mask.reshape(shape), n=signal.shape[axis], axis=axis)
        return filtered.astype(np.float32)


def hilbert_envelope(rf_signal: np.ndarray, axis: int = -1) -> np.ndarray:
    """Вычисляет аналитическую огибающую амплитуды по Гильберту."""
    try:
        from scipy.signal import hilbert  # type: ignore

        return np.abs(hilbert(rf_signal, axis=axis)).astype(np.float32)
    except ImportError:
        n = rf_signal.shape[axis]
        spec = np.fft.fft(rf_signal, axis=axis)
        h = np.zeros(n, dtype=np.float32)
        if n % 2 == 0:
            h[0] = h[n // 2] = 1.0
            h[1 : n // 2] = 2.0
        else:
            h[0] = 1.0
            h[1 : (n + 1) // 2] = 2.0
        shape = [1] * rf_signal.ndim
        shape[axis] = n
        analytic = np.fft.ifft(spec * h.reshape(shape), axis=axis)
        return np.abs(analytic).astype(np.float32)


def wavelet_denoise_2d(matrix: np.ndarray, wavelet: str = "db4", level: int = 2) -> np.ndarray:
    """Мягкий 2D вейвлет-денойзинг для B/S-сканов огибающей."""
    try:
        import pywt  # type: ignore
    except ImportError:
        return matrix.astype(np.float32)

    coeffs = pywt.wavedec2(matrix, wavelet=wavelet, level=level)
    detail = coeffs[-1][0]
    sigma = float(np.median(np.abs(detail))) / 0.6745 if detail.size else 0.0
    threshold = sigma * np.sqrt(2.0 * np.log(max(matrix.size, 2)))
    new_coeffs = [coeffs[0]]
    for cH, cV, cD in coeffs[1:]:
        new_coeffs.append(
            (
                pywt.threshold(cH, threshold, mode="soft"),
                pywt.threshold(cV, threshold, mode="soft"),
                pywt.threshold(cD, threshold, mode="soft"),
            )
        )
    rec = pywt.waverec2(new_coeffs, wavelet=wavelet)
    return rec[: matrix.shape[0], : matrix.shape[1]].astype(np.float32)


def suppress_noise_floor(
    envelope: np.ndarray,
    k_sigma: float = 3.0,
    is_rf_signed: bool = False,
) -> np.ndarray:
    """Подавляет структурный шум («траву») строго на потоке огибающей."""
    if is_rf_signed or np.any(envelope < -1e-6):
        raise ValueError(
            "suppress_noise_floor must only run on non-negative amplitude envelopes, "
            "not signed RF signals (prevents TOFD/crack-tip phase destruction)."
        )
    med = float(np.median(envelope))
    mad = float(np.median(np.abs(envelope - med))) / 0.6745
    sigma = mad if mad > 1e-8 else float(np.std(envelope))
    threshold = med + k_sigma * sigma
    cleaned = np.maximum(0.0, envelope - threshold)
    return cleaned.astype(np.float32)


def process_dual_stream(
    raw_cube: np.ndarray,
    fs_hz: float,
    lowcut_hz: float = 1.5e6,
    highcut_hz: float = 9.0e6,
    k_sigma: float = 3.0,
    apply_wavelet: bool = True,
) -> DualStreamDSPResult:
    """Выполняет двухпотоковую ЦОС: сохраняет фазу RF и очищает огибающую."""
    rf_clean = bandpass_butterworth_rf(raw_cube, fs_hz=fs_hz, lowcut_hz=lowcut_hz, highcut_hz=highcut_hz, axis=-1)
    env = hilbert_envelope(rf_clean, axis=-1)
    if apply_wavelet and env.ndim == 3:
        for b in range(env.shape[1]):
            env[:, b, :] = wavelet_denoise_2d(env[:, b, :])
        env = np.maximum(0.0, env)
    env_clean = suppress_noise_floor(env, k_sigma=k_sigma, is_rf_signed=False)
    return DualStreamDSPResult(rf_clean=rf_clean, envelope_clean=env_clean)
