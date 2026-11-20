"""Многопроходная трассировка лучей (1st/2nd/3rd leg) с учётом кривизны трубы и маскирования геометрии."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class WeldGeometryConfig:
    """Параметры сварного шва и призмы для трассировки лучей."""

    wall_thickness_t_mm: float
    outer_diameter_od_mm: float | None = None
    bevel_type: str = "V-bevel"
    bevel_angle_deg: float = 30.0
    root_gap_mm: float = 2.0
    cap_width_mm: float = 14.0
    cap_height_mm: float = 2.5
    root_penetration_mm: float = 1.5
    probe_index_offset_mm: float = 20.0


@dataclass
class RayTracePoint:
    """Физическая точка в сечении шва, восстановленная по углу и времени прихода."""

    y_transverse_offset_mm: float
    depth_z_mm: float
    leg_index: int
    sound_path_mm: float


def trace_beam_point(
    tof_metal_us: float,
    beam_angle_deg: float,
    sound_velocity_mps: float,
    geom: WeldGeometryConfig,
    probe_side_sign: float = -1.0,
) -> RayTracePoint:
    """Пересчитывает время пролета в металле в (y, z, leg_index) с поправкой на кривизну трубы."""
    # Скорость м/с -> мм/мкс: 3242.5 м/с = 3.2425 мм/мкс; эхо-метод: путь туда и обратно => / 2
    v_mm_us = sound_velocity_mps * 1e-3
    sound_path_mm = 0.5 * max(0.0, tof_metal_us) * v_mm_us
    theta = math.radians(beam_angle_deg)

    # Поправка на кривизну наружной стенки трубы по эффективному углу ввода
    curvature_corr = 0.0
    if geom.outer_diameter_od_mm and geom.outer_diameter_od_mm > 2.0 * geom.wall_thickness_t_mm:
        radius = 0.5 * geom.outer_diameter_od_mm
        curvature_corr = math.degrees(math.asin(min(0.99, (geom.wall_thickness_t_mm / radius) * math.sin(theta)))) * 0.25
    eff_theta = math.radians(max(5.0, min(85.0, beam_angle_deg + curvature_corr)))

    full_skip_z = max(1e-3, geom.wall_thickness_t_mm)
    vertical_travel = sound_path_mm * math.cos(eff_theta)
    leg_index = int(vertical_travel // full_skip_z) + 1
    rem = vertical_travel % full_skip_z
    depth_z = rem if (leg_index % 2 == 1) else (full_skip_z - rem)

    # Поперечное смещение относительно оси шва (y = 0 — центр шва)
    surface_proj = sound_path_mm * math.sin(eff_theta)
    y_offset = probe_side_sign * geom.probe_index_offset_mm + (-probe_side_sign) * surface_proj
    return RayTracePoint(
        y_transverse_offset_mm=round(y_offset, 3),
        depth_z_mm=round(depth_z, 3),
        leg_index=leg_index,
        sound_path_mm=round(sound_path_mm, 3),
    )


def is_geometric_false_echo(point: RayTracePoint, geom: WeldGeometryConfig, tolerance_mm: float = 1.2) -> bool:
    """Проверяет попадание эхо-сигнала в зону ложных отражений от валика (Cap) или провисания корня (Root)."""
    half_cap = 0.5 * geom.cap_width_mm + tolerance_mm
    half_root = 0.5 * geom.root_gap_mm + tolerance_mm

    # Отражение от границы наружного валика усиления на 2-м проходе (z вблизи 0)
    near_cap_edge = point.depth_z_mm <= tolerance_mm and (abs(abs(point.y_transverse_offset_mm) - half_cap) <= tolerance_mm)
    # Провисание корня (по центру оси шва ниже донной поверхности, отражение в корне при z ≈ t и не выходящее на кромку)
    near_root_crown = (
        abs(point.depth_z_mm - geom.wall_thickness_t_mm) <= 0.6
        and point.leg_index == 1
        and abs(point.y_transverse_offset_mm) <= half_root
        and point.sound_path_mm > (geom.wall_thickness_t_mm / max(0.2, math.cos(math.radians(60.0))))
    )
    return bool(near_cap_edge or near_root_crown)
