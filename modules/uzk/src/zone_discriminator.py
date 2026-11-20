"""Зональная дискриминация тела сварного шва (Root, HotPass, Fill_1..N, Cap)."""

from __future__ import annotations

import math

from modules.uzk.src.ray_tracing import WeldGeometryConfig


def classify_weld_zone(
    depth_z_mm: float,
    y_transverse_offset_mm: float,
    geom: WeldGeometryConfig,
    fill_passes: int = 2,
) -> str:
    """Привязывает найденный дефект к анатомической зоне разделки сварного шва."""
    t = max(geom.wall_thickness_t_mm, 1.0)
    half_groove_at_z = 0.5 * geom.root_gap_mm + max(0.0, t - depth_z_mm) * math.tan(math.radians(geom.bevel_angle_deg))
    if abs(y_transverse_offset_mm) > max(half_groove_at_z, 0.5 * geom.cap_width_mm) + 2.5:
        return "BaseMetal"

    rel_depth = depth_z_mm / t
    if rel_depth >= 0.82:
        return "Root"
    if rel_depth >= 0.65:
        return "HotPass"
    if rel_depth <= 0.16:
        return "Cap"

    # Распределение по слоям заполнения Fill_1 .. Fill_N (снизу вверх)
    fill_span = 0.65 - 0.16
    pos_from_bottom = (0.65 - rel_depth) / fill_span
    layer_idx = min(fill_passes, max(1, int(pos_from_bottom * fill_passes) + 1))
    return f"Fill_{layer_idx}"
