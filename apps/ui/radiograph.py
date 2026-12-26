"""Run the shared RK pipeline for an image sent by the local desktop UI."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import numpy as np
from PIL import Image

from heimdall_core.profiles import load_enterprise_profile
from heimdall_core.schemas import WeldContext
from modules.rk.src.demo_detector import DemoRKDetector
from modules.rk.src.engine import RKEngine
from modules.rk.src.preprocessor import load_radiograph, normalize_to_three_window_pseudo_rgb

MAX_UPLOAD = 32 * 1024 * 1024
MAX_PIXELS = 12_000_000
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".dcm", ".diconde"}
ASSETS_DIR = Path(__file__).with_name("static") / "assets"
FIXTURE = ASSETS_DIR / "demo-radiograph.png"
EXTRA_DEMO_ISSUES: dict[str, list[dict[str, object]]] = {
    "mock-crack-plate.png": [
        {
            "id": "crack",
            "kind": "crack",
            "decision": "pending",
            "length": 48.2,
            "width": 0.9,
            "box": [0.020, 0.700, 0.940, 0.072],
            "comment": "",
        },
    ],
}


def analyze_upload(
    contents: bytes, filename: str, context: WeldContext, storage: Path, *, demo_enabled: bool,
) -> dict[str, object]:
    suffix = Path(filename).suffix.lower()
    if suffix not in IMAGE_EXTENSIONS:
        raise ValueError("Поддерживаются TIFF, DICOM, PNG и JPEG.")
    with TemporaryDirectory() as work:
        source = Path(work) / ("radiograph" + suffix)
        source.write_bytes(contents)
        try:
            asset = load_radiograph(source, max_pixels=MAX_PIXELS)
        except ModuleNotFoundError as exc:
            if exc.name != "pydicom":
                raise
            raise ValueError("Для DICOM установите дополнение vision или выберите TIFF/PNG.") from exc
        except (OSError, ValueError, TypeError, AttributeError, RuntimeError, NotImplementedError,
                Image.DecompressionBombError) as exc:
            raise ValueError("Не удалось прочитать снимок. Проверьте формат и размер.") from exc

    pixels = asset.array
    if (pixels.ndim not in (2, 3) or min(pixels.shape[:2]) < 2
            or (pixels.ndim == 3 and pixels.shape[2] not in (2, 3, 4))
            or not np.isfinite(pixels).all()):
        raise ValueError("Для анализа нужен один двумерный кадр.")
    if pixels.ndim == 3 and pixels.shape[2] in (2, 4):
        pixels = pixels[:, :, :-1]
        asset.array = pixels[:, :, 0] if pixels.shape[2] == 1 else pixels
        pixels = asset.array

    matched_extra: str | None = None
    demo_primary = False
    if demo_enabled:
        demo_primary = np.array_equal(pixels, load_radiograph(FIXTURE).array)
        if not demo_primary:
            for asset_name in EXTRA_DEMO_ISSUES:
                if np.array_equal(pixels, load_radiograph(ASSETS_DIR / asset_name).array):
                    matched_extra = asset_name
                    break
    demo_fixture = demo_primary or matched_extra is not None
    engine = RKEngine(detector=DemoRKDetector() if demo_primary else None)
    identifier = uuid4().hex
    result = engine.analyze_asset(
        asset, filename, context, load_enterprise_profile(), identifier, demonstration=demo_fixture,
    )

    if pixels.dtype == np.uint8:
        preview = Image.fromarray(pixels)
    else:
        window = normalize_to_three_window_pseudo_rgb(pixels, asset.bit_depth)[:, :, 1]
        preview = Image.fromarray(np.rint(window * 255).astype(np.uint8))
    preview.thumbnail((2000, 2000))
    buffer = BytesIO()
    preview.save(buffer, format="PNG")
    storage.mkdir(parents=True, exist_ok=True)
    (storage / (identifier + ".png")).write_bytes(buffer.getvalue())

    height, width = pixels.shape[:2]
    issues: list[dict[str, object]] = []
    if matched_extra is not None:
        issues = [dict(item) for item in EXTRA_DEMO_ISSUES[matched_extra]]
    elif demo_primary:
        for detection in result.detections:
            x0, y0, x1, y1 = detection.geometry_canvas.bbox_px
            issues.append({
                "id": detection.defect_id,
                "kind": detection.defect_id,
                "decision": "pending" if detection.defect_id == "fusion" else "confirmed",
                "length": detection.metrics_mm.length_mm,
                "width": detection.metrics_mm.width_mm,
                "box": [x0 / width, y0 / height, (x1 - x0) / width, (y1 - y0) / height],
                "comment": "",
            })
    return {
        "id": identifier,
        "imageUrl": "/api/preview/" + identifier + ".png",
        "imageSize": [preview.width, preview.height],
        "demoFixture": demo_fixture,
        "qa": result.qa_gate.model_dump(mode="json"),
        "issues": issues,
    }
