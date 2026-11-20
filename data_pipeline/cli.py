"""CLI DataOps: аудит модальности, дедупликация и групповое разбиение коллекции изображений."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml

from data_pipeline.conflict_resolver import audit_label_completeness, resolve_group_conflicts
from data_pipeline.dedup import cluster_duplicates, fingerprint_image
from data_pipeline.modality_audit import ModalityDecision, inspect_image_modality
from data_pipeline.split_builder import DatasetRecord, build_leakage_free_splits
from data_pipeline.taxonomy import TaxonomyRegistry


def _load_yolo_class_names(data_yaml: str | Path | None) -> dict[str, str]:
    if not data_yaml:
        return {}
    p = Path(data_yaml)
    if not p.exists():
        return {}
    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    names = raw.get("names", {})
    if isinstance(names, list):
        return {str(idx): str(name) for idx, name in enumerate(names)}
    if isinstance(names, dict):
        return {str(k): str(v) for k, v in names.items()}
    return {}


def run_directory_audit(
    images_dir: str | Path,
    labels_dir: str | Path | None,
    output_dir: str | Path,
    source_name: str = "local_source",
    data_yaml: str | Path | None = None,
    verified_negative_sources: set[str] | None = None,
) -> dict[str, Any]:
    """Запускает полный аудит папки изображений с опциональной YOLO-разметкой."""
    img_root = Path(images_dir)
    lbl_root = Path(labels_dir) if labels_dir else None
    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    taxonomy = TaxonomyRegistry()
    yolo_names = _load_yolo_class_names(data_yaml or (img_root.parent / "data.yaml"))
    image_exts = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}
    image_files = sorted(p for p in img_root.rglob("*") if p.suffix.lower() in image_exts)

    fingerprints = []
    raw_records: dict[str, dict[str, Any]] = {}
    rk_pool_ids: list[str] = []
    vik_quarantine_ids: list[str] = []
    uncertain_ids: list[str] = []

    for idx, img_path in enumerate(image_files):
        rid = f"img_{idx:06d}"
        mod = inspect_image_modality(img_path)
        fp = fingerprint_image(rid, img_path)

        anns: list[dict[str, Any]] = []
        has_lbl = False
        if lbl_root:
            lbl_path = lbl_root / f"{img_path.stem}.txt"
            if lbl_path.exists():
                has_lbl = True
                for line in lbl_path.read_text(encoding="utf-8").splitlines():
                    parts = line.strip().split()
                    if len(parts) >= 5:
                        raw_cls = yolo_names.get(parts[0], parts[0])
                        res = taxonomy.resolve(raw_cls)
                        anns.append({"canonical": res.canonical, "bbox": [float(v) for v in parts[1:5]]})

        lbl_audit = audit_label_completeness(
            rid,
            source_name,
            has_lbl,
            len(anns),
            verified_negative_sources=verified_negative_sources,
        )

        raw_records[rid] = {
            "record_id": rid,
            "source": source_name,
            "image_path": str(img_path),
            "modality": mod.modality.value,
            "is_fake_16bit": mod.is_fake_16bit,
            "label_status": lbl_audit.label_status,
            "annotations": anns,
        }

        if mod.modality == ModalityDecision.RADIOGRAPH:
            rk_pool_ids.append(rid)
            fingerprints.append(fp)
        elif mod.modality == ModalityDecision.RGB_SURFACE_PHOTO:
            vik_quarantine_ids.append(rid)
        else:
            uncertain_ids.append(rid)

    group_map = cluster_duplicates(fingerprints) if fingerprints else {}
    grouped: dict[str, list[dict[str, Any]]] = {}
    for rid in rk_pool_ids:
        gid = group_map[rid]
        raw_records[rid]["leakage_group_id"] = gid
        grouped.setdefault(gid, []).append(raw_records[rid])

    clean_records: list[DatasetRecord] = []
    conflict_groups = 0
    for gid, recs in grouped.items():
        winner, has_conflict, _note = resolve_group_conflicts(recs, taxonomy.source_priority)
        if has_conflict:
            conflict_groups += 1
        if winner:
            classes = [a["canonical"] for a in winner["annotations"]]
            clean_records.append(
                DatasetRecord(
                    record_id=winner["record_id"],
                    source=winner["source"],
                    leakage_group_id=gid,
                    classes=classes,
                    image_path=winner["image_path"],
                )
            )

    split_report = build_leakage_free_splits(clean_records) if clean_records else None
    summary = {
        "total_images_scanned": len(image_files),
        "rk_radiographs_count": len(rk_pool_ids),
        "vik_rgb_quarantined_count": len(vik_quarantine_ids),
        "uncertain_modality_count": len(uncertain_ids),
        "dedup_groups": len(grouped),
        "conflict_groups_detected": conflict_groups,
        "split_counts": split_report.split_counts if split_report else {},
        "cross_split_group_leaks": split_report.cross_split_group_leaks if split_report else 0,
        "insufficient_support_classes": split_report.insufficient_support_classes if split_report else [],
        "vik_quarantine_files": [raw_records[rid]["image_path"] for rid in vik_quarantine_ids],
    }

    (out_root / "dataops_audit_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="HEIMDALL DataOps Pipeline Audit")
    parser.add_argument("--images_dir", required=True)
    parser.add_argument("--labels_dir", default=None)
    parser.add_argument("--data_yaml", default=None)
    parser.add_argument("--output_dir", required=True)
    parser.add_argument("--source_name", default="local_source")
    args = parser.parse_args()
    res = run_directory_audit(args.images_dir, args.labels_dir, args.output_dir, args.source_name, args.data_yaml)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
