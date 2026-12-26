"""Fixed annotations for the bundled radiograph used in demonstrations."""

from heimdall_core.schemas import CanvasGeometry, DefectMetricsMM, DetectionItem
from modules.rk.src.preprocessor import TilePatch


class DemoRKDetector:
    """Implements the tiled detector interface for a recognized demo fixture."""

    def predict_tiles(
        self, tiles: list[TilePatch], scale_px_per_mm: float | None = None,
    ) -> list[DetectionItem]:
        width = max(tile.x0 + tile.tensor.shape[1] for tile in tiles)
        height = max(tile.y0 + tile.tensor.shape[0] for tile in tiles)
        annotations = (
            ("crack", "crack", "Трещина", (0.160, 0.435, 0.212, 0.112), 12.4, 0.4),
            ("fusion", "lack_of_penetration", "Непровар", (0.468, 0.509, 0.240, 0.064), 8.2, 0.7),
            ("pore", "gas_pore", "Пора", (0.785, 0.460, 0.057, 0.080), 1.1, 1.1),
        )
        return [
            DetectionItem(
                defect_id=key,
                canonical_class=kind,
                display_name_ru=label,
                confidence=0.55 if key == "fusion" else 0.96,
                geometry_canvas=CanvasGeometry(
                    bbox_px=[x * width, y * height, (x + w) * width, (y + h) * height],
                ),
                metrics_mm=DefectMetricsMM(length_mm=length, width_mm=width_mm),
            )
            for key, kind, label, (x, y, w, h), length, width_mm in annotations
        ]
