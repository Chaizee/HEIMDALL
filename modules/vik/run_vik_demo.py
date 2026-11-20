"""Демонстрационный скрипт модуля ВИК."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from heimdall_core.contracts import to_legacy_vik_json
from heimdall_core.profiles import load_enterprise_profile
from heimdall_core.schemas import VIKCaptureMode, WeldContext
from modules.vik.src.engine import VIKEngine


def main() -> None:
    parser = argparse.ArgumentParser(description="HEIMDALL VIK demo runner")
    parser.add_argument("--image", required=True)
    parser.add_argument("--thickness", type=float, default=12.0)
    parser.add_argument("--level", default="B")
    parser.add_argument("--scale", type=float, default=None)
    parser.add_argument("--mode", choices=["2d", "3d"], default="2d")
    parser.add_argument("--legacy", action="store_true")
    args = parser.parse_args()

    profile = load_enterprise_profile()
    ctx = WeldContext(wall_thickness_t_mm=args.thickness, target_quality_level=args.level)
    mode = VIKCaptureMode.MODE_3D_PROFILE if args.mode == "3d" else VIKCaptureMode.MODE_2D_RGB
    engine = VIKEngine(scale_px_per_mm=args.scale, capture_mode=mode)
    result = engine.run(args.image, ctx, profile, study_id=f"demo_{Path(args.image).stem}")
    out = to_legacy_vik_json(result) if args.legacy else result.model_dump(mode="json")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
