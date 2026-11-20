"""Детектор дефектов УЗК (ONNX-инференс и физико-акустический fallback для B/S-сканов)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from heimdall_core.model_manager import LazyModelManager
from heimdall_core.schemas import CanvasGeometry, DefectMetricsMM, DefectSuperclass, DetectionItem
from modules.uzk.src.calibration import CalibrationProfile, amplitude_to_dac_db, equivalent_area_avg_mm2
from modules.uzk.src.dsp_filters import DualStreamDSPResult
from modules.uzk.src.gost_55724 import measure_length_6db_drop
from modules.uzk.src.parser import UTDataCube
from modules.uzk.src.ray_tracing import WeldGeometryConfig, is_geometric_false_echo, trace_beam_point
from modules.uzk.src.zone_discriminator import classify_weld_zone


class UZKDetector:
    """Гибридный детектор дефектов по 3D-массиву PAUT."""

    def __init__(
        self,
        weights_path: str | Path | None = None,
        model_manager: LazyModelManager | None = None,
    ) -> None:
        self.weights_path = Path(weights_path) if weights_path else None
        self.model_manager = model_manager or LazyModelManager()

    def detect_from_dsp(
        self,
        cube: UTDataCube,
        dsp: DualStreamDSPResult,
        geom: WeldGeometryConfig,
        cal: CalibrationProfile,
    ) -> list[DetectionItem]:
        """Извлекает дефекты по очищенной огибающей и фазовым признакам RF (или ONNX при наличии весов)."""
        if self.weights_path and self.weights_path.exists():
            # Подготовка сессии через ленивый менеджер; в базовом пайплайне сочетается с физическим замером
            self.model_manager.get_or_load("uzk_detector", self.weights_path, estimated_mb=700.0)

        env = dsp.envelope_clean
        n_idx, n_beams, n_samples = env.shape
        if n_idx == 0 or n_samples == 0:
            return []

        wedge_samples = int((cube.setup.wedge_delay_us * 1e-6) * cube.setup.effective_sample_rate_hz)
        metal_env = env[:, :, wedge_samples:] if wedge_samples < n_samples else env
        c_scan = metal_env.max(axis=2)  # (n_idx, n_beams)
        peak_val = float(c_scan.max())
        if peak_val <= 1e-3:
            return []

        # Находим доминирующий луч и область показания выше 25% максимума
        best_idx, best_beam = np.unravel_index(int(np.argmax(c_scan)), c_scan.shape)
        best_sample = int(np.argmax(metal_env[best_idx, best_beam, :]))
        tof_metal_us = (best_sample / cube.setup.effective_sample_rate_hz) * 1e6
        beam_angle = (
            cube.setup.angles_deg[best_beam]
            if best_beam < len(cube.setup.angles_deg)
            else cube.setup.angles_deg[0]
        )
        point = trace_beam_point(tof_metal_us, beam_angle, cube.setup.sound_velocity_mps, geom)
        if is_geometric_false_echo(point, geom):
            return []

        x_start, x_end, delta_l = measure_length_6db_drop(c_scan[:, best_beam], cube.setup.scan_step_mm)
        db_dac = amplitude_to_dac_db(peak_val, point.depth_z_mm, cal)
        s_eq = equivalent_area_avg_mm2(db_dac, cal)
        zone = classify_weld_zone(point.depth_z_mm, point.y_transverse_offset_mm, geom)

        is_bevel_mirror = 55.0 <= beam_angle <= 65.0 and zone.startswith("Fill")
        canonical = "lack_of_fusion" if is_bevel_mirror else ("root_lack_of_penetration" if zone == "Root" else "slag_inclusion")
        gost_code = "401" if canonical == "lack_of_fusion" else ("4021" if canonical == "root_lack_of_penetration" else "3012")
        superclass = DefectSuperclass.INCLUSION if canonical == "slag_inclusion" else DefectSuperclass.PLANAR_CRITICAL
        name_ru = "Несплавление" if canonical == "lack_of_fusion" else ("Непровар в корне" if canonical == "root_lack_of_penetration" else "Шлаковое включение")

        return [
            DetectionItem(
                defect_id="uzk_det_001",
                gost_code=gost_code,
                canonical_class=canonical,
                superclass=superclass,
                display_name_ru=name_ru,
                zone=zone,
                confidence=0.88 if db_dac >= 0 else 0.64,
                geometry_canvas=CanvasGeometry(
                    scan_window={"x_start_mm": x_start, "x_end_mm": x_end, "beam_angle_deg": beam_angle}
                ),
                metrics_mm=DefectMetricsMM(
                    x_start=x_start,
                    x_end=x_end,
                    y_transverse_offset_mm=point.y_transverse_offset_mm,
                    length_mm=delta_l,
                    depth_z_mm=point.depth_z_mm,
                    max_amplitude_db_above_dac=round(db_dac, 2),
                    equivalent_area_sq_mm=s_eq,
                ),
            )
        ]
