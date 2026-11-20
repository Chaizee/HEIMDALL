"""Сборка датасета ВИК (включая цветные фото сварки, переведённые из карантина РК)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from data_pipeline.dedup import cluster_duplicates, fingerprint_image
from data_pipeline.modality_audit import ModalityDecision, inspect_image_modality
from data_pipeline.split_builder import DatasetRecord, build_leakage_free_splits


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare VIK surface weld dataset")
    parser.add_argument("--images_dir", required=True)
    parser.add_argument("--output_dir", default="data/processed/vik")
    parser.add_argument("--source_name", default="vik_pool")
    args = parser.parse_args()

    img_root = Path(args.images_dir)
    out_root = Path(args.output_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in img_root.rglob("*") if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp"})

    fps = []
    valid_paths: dict[str, str] = {}
    for idx, p in enumerate(files):
        if inspect_image_modality(p).modality != ModalityDecision.RADIOGRAPH:
            rid = f"vik_{idx:06d}"
            fps.append(fingerprint_image(rid, p))
            valid_paths[rid] = str(p)

    groups = cluster_duplicates(fps) if fps else {}
    recs = [
        DatasetRecord(
            record_id=rid,
            source=args.source_name,
            leakage_group_id=groups[rid],
            classes=[],
            image_path=path,
        )
        for rid, path in valid_paths.items()
    ]
    report = build_leakage_free_splits(recs) if recs else None
    payload = {
        "total_scanned": len(files),
        "vik_rgb_accepted": len(recs),
        "split_counts": report.split_counts if report else {},
        "cross_split_group_leaks": report.cross_split_group_leaks if report else 0,
    }
    (out_root / "vik_dataset_summary.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
