"""Демонстрационный скрипт модуля РК (вывод канонического и legacy-JSON контрактов)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from heimdall_core.contracts import to_legacy_rk_json
from heimdall_core.profiles import load_enterprise_profile
from heimdall_core.schemas import WeldContext
from modules.rk.src.engine import RKEngine


def main() -> None:
    parser = argparse.ArgumentParser(description="HEIMDALL RK demo runner")
    parser.add_argument("--image", required=True)
    parser.add_argument("--thickness", type=float, default=12.0)
    parser.add_argument("--quality_class", type=int, default=3)
    parser.add_argument("--weights", default=None)
    parser.add_argument("--legacy", action="store_true")
    args = parser.parse_args()

    profile = load_enterprise_profile()
    ctx = WeldContext(wall_thickness_t_mm=args.thickness, target_quality_class=args.quality_class)
    engine = RKEngine(weights_path=args.weights)
    result = engine.run(args.image, ctx, profile, study_id=f"demo_{Path(args.image).stem}")
    out = to_legacy_rk_json(result) if args.legacy else result.model_dump(mode="json")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
