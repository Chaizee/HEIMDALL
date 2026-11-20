"""Двухуровневый аудит качества радиографического снимка (ГОСТ ISO 17636-2-2017)."""

from __future__ import annotations

import numpy as np

from heimdall_core.schemas import QACheckItem, QACheckStatus, QAGateResult, QAGateStatus


def compute_snr_cnr(
    image: np.ndarray,
    weld_band_fraction: tuple[float, float] = (0.35, 0.65),
) -> tuple[float, float]:
    """Оценивает отношение сигнал/шум (SNR) в основном металле и контраст-к-шуму (CNR)."""
    arr = image.astype(np.float64)
    if arr.ndim == 3:
        arr = arr.mean(axis=2)
    h = arr.shape[0]
    y0 = int(h * weld_band_fraction[0])
    y1 = max(y0 + 1, int(h * weld_band_fraction[1]))

    weld_strip = arr[y0:y1, :]
    top = arr[:y0, :]
    bot = arr[y1:, :]
    parent = np.concatenate([top, bot], axis=0) if (top.size or bot.size) else arr

    parent_mean = float(np.mean(parent))
    # Оцениваем локальный шум через разности соседних пикселей (устойчиво к градиенту толщины)
    dx = np.diff(parent, axis=1)
    sigma_noise = float(np.std(dx)) / np.sqrt(2.0) if dx.size else float(np.std(parent))
    sigma_noise = max(sigma_noise, 1e-3)

    snr = parent_mean / sigma_noise
    cnr = abs(float(np.mean(weld_strip)) - parent_mean) / sigma_noise
    return round(snr, 2), round(cnr, 2)


def evaluate_rk_quality_gate(
    image: np.ndarray,
    bit_depth: int,
    sr_b_um: float | None = None,
    iqi_detected: str | None = None,
    iqi_required: str = "W12",
    marking_ocr: str | None = None,
    snr_normalized_min: float = 70.0,
    snr_raw_fallback_min: float = 35.0,
    engineer_confirmed: bool = False,
) -> QAGateResult:
    """Проводит входной аудит радиограммы без фальсификации отсутствующего SR_b."""
    snr, cnr = compute_snr_cnr(image)
    checks: list[QACheckItem] = []

    checks.append(
        QACheckItem(
            code="BIT_DEPTH",
            status=QACheckStatus.PASS if bit_depth >= 12 else QACheckStatus.WARN,
            value=bit_depth,
            required=12,
            detail="Рекомендуется 12–16 бит без сжатия JPG" if bit_depth < 12 else "Высокоразрядный снимок",
        )
    )

    if sr_b_um is not None and sr_b_um > 0:
        snr_n = round(snr * (88.6 / sr_b_um), 2)
        snr_status = QACheckStatus.PASS if snr_n >= snr_normalized_min else QACheckStatus.FAIL
        checks.append(
            QACheckItem(
                code="SNR_NORMALIZED",
                status=snr_status,
                value=snr_n,
                required=snr_normalized_min,
                detail="Нормализованное отношение сигнал/шум ГОСТ ISO 17636-2",
            )
        )
    else:
        snr_status = QACheckStatus.WARN if snr >= snr_raw_fallback_min else QACheckStatus.FAIL
        checks.append(
            QACheckItem(
                code="SNR_NORMALIZED",
                status=snr_status,
                value=snr,
                required=snr_raw_fallback_min,
                detail="SR_b отсутствует в метаданных: рассчитан ненормализованный SNR, требуется проверка эталона инженером",
            )
        )

    if iqi_detected is not None:
        iqi_ok = iqi_detected == iqi_required
        checks.append(
            QACheckItem(
                code="IQI_SENSITIVITY",
                status=QACheckStatus.PASS if iqi_ok else QACheckStatus.FAIL,
                value=iqi_detected,
                required=iqi_required,
                detail="Чувствительность по проволочному/канавочному эталону",
            )
        )
    else:
        checks.append(
            QACheckItem(
                code="IQI_SENSITIVITY",
                status=QACheckStatus.PASS if engineer_confirmed else QACheckStatus.WARN,
                value="Подтверждено инженером" if engineer_confirmed else None,
                required=iqi_required,
                detail="Эталон требует подтверждения видимости проволоки на экране 1:1",
            )
        )

    if marking_ocr:
        checks.append(
            QACheckItem(
                code="MARKING_OCR",
                status=QACheckStatus.PASS,
                value=marking_ocr,
                detail=f"Маркировка распознана: {marking_ocr}",
            )
        )

    has_fail = any(c.status == QACheckStatus.FAIL for c in checks)
    has_warn = any(c.status == QACheckStatus.WARN for c in checks)

    if has_fail:
        status = QAGateStatus.FAIL
    elif has_warn and not engineer_confirmed:
        status = QAGateStatus.NEEDS_CONFIRMATION
    else:
        status = QAGateStatus.PASS

    return QAGateResult(
        applicable_standard="ГОСТ ISO 17636-2-2017",
        status=status,
        engineer_confirmed=engineer_confirmed,
        checks=checks,
    )
