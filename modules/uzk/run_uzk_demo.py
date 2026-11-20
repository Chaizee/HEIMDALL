"""Демонстрационный скрипт модуля УЗК (PAUT / Dual-Stream DSP / ГОСТ Р 55724)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from heimdall_core.contracts import to_legacy_uzk_json
from heimdall_core.profiles import load_enterprise_profile
from heimdall_core.schemas import WeldContext
from modules.uzk.src.engine import UZKEngine


def main() -> None:
    parser = argparse.ArgumentParser(description="HEIMDALL UZK demo runner")
    parser.add_argument("--scan", required=True)
    parser.add_argument("--thickness", type=float, default=14.0)
    parser.add_argument("--od", type=float, default=325.0)
    parser.add_argument("--category", default="Category_I")
    parser.add_argument("--legacy", action="store_true")
    args = parser.parse_args()

    profile = load_enterprise_profile()
    ctx = WeldContext(
        wall_thickness_t_mm=args.thickness,
        pipe_diameter_od_mm=args.od,
        pipeline_category=args.category,
    )
    engine = UZKEngine()
    result = engine.run(args.scan, ctx, profile, study_id=f"demo_{Path(args.scan).stem}")
    out = to_legacy_uzk_json(result) if args.legacy else result.model_dump(mode="json")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
