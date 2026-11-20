"""Тесты DataOps-пайплайна (Пункт 2): таксономия EDA, модальный карантин, pHash-дедуп и групповые сплиты."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from data_pipeline.cli import run_directory_audit
from data_pipeline.conflict_resolver import audit_label_completeness, resolve_group_conflicts
from data_pipeline.dedup import cluster_duplicates, fingerprint_image
from data_pipeline.modality_audit import ModalityDecision, inspect_array_modality
from data_pipeline.split_builder import DatasetRecord, build_leakage_free_splits
from data_pipeline.taxonomy import audit_class_mapping_json


def test_real_priority1_class_mapping_resolves_completely() -> None:
    """Проверяет фактический class_mapping.json из RK_priority_1_report через иерархическую таксономию."""
    mapping_path = Path(__file__).resolve().parents[1] / "RK_priority_1_report" / "priority_1_report" / "class_mapping.json"
    audit = audit_class_mapping_json(mapping_path)
    assert audit["total_mappings"] == 36
    assert audit["unmapped_count"] == 0
    assert audit["role_counts"]["quality_reference"] == 3  # iqi_1, iqi_2, iqi_3


def test_modality_audit_separates_radiograph_from_rgb_photo_and_fake_16bit() -> None:
    gray_xray = np.full((64, 64, 3), 128, dtype=np.uint8)
    res_xray = inspect_array_modality(gray_xray, container_bit_depth=8)
    assert res_xray.modality == ModalityDecision.RADIOGRAPH
    assert res_xray.recommended_pool == "RK"

    # Цветное фото сварного шва (оранжевая ржавчина / цвета побежалости)
    rgb_photo = np.zeros((64, 64, 3), dtype=np.uint8)
    rgb_photo[:, :, 0] = 190
    rgb_photo[:, :, 1] = 110
    rgb_photo[:, :, 2] = 45
    res_rgb = inspect_array_modality(rgb_photo, container_bit_depth=8)
    assert res_rgb.modality == ModalityDecision.RGB_SURFACE_PHOTO
    assert res_rgb.recommended_pool == "VIK_CANDIDATE"

    # Фейковый 16-бит (8-битная картинка, пересохранённая в uint16 без новых градаций)
    fake16 = np.linspace(0, 200, 64, dtype=np.uint16)[None, :].repeat(64, axis=0)
    res_fake16 = inspect_array_modality(fake16, container_bit_depth=16)
    assert res_fake16.is_fake_16bit is True


def test_perceptual_dedup_clusters_resized_copies_and_split_prevents_leakage(tmp_path: Path) -> None:
    base = np.zeros((128, 128), dtype=np.uint8)
    base[40:88, :] = 200
    base[58:66, 20:100] = 50
    p1 = tmp_path / "weld_001.png"
    p2 = tmp_path / "weld_001_copy_resized.png"
    Image.fromarray(base).save(p1)
    Image.fromarray(base).resize((96, 96)).save(p2)

    fp1 = fingerprint_image("r1", p1)
    fp2 = fingerprint_image("r2", p2)
    groups = cluster_duplicates([fp1, fp2])
    assert groups["r1"] == groups["r2"]

    # Разбиение с несколькими группами и редким классом burn_through
    records = [
        DatasetRecord("r1", "gazprom_radiographs", groups["r1"], ["crack"]),
        DatasetRecord("r2", "roboflow", groups["r2"], ["crack"]),
        DatasetRecord("r3", "gazprom_radiographs", "grp_a", ["gas_pore"]),
        DatasetRecord("r4", "gazprom_radiographs", "grp_b", ["gas_pore"]),
        DatasetRecord("r5", "roboflow", "grp_c", ["crack"]),
        DatasetRecord("r6", "gazprom_radiographs", "grp_d", ["burn_through"]),
        DatasetRecord("r7", "roboflow", "grp_e", ["lack_of_fusion"]),
        DatasetRecord("r8", "roboflow", "grp_f", ["gas_pore"]),
    ]
    report = build_leakage_free_splits(records, ratios=(0.6, 0.2, 0.2), min_class_support=3)
    assert report.cross_split_group_leaks == 0
    assert report.assignments["r1"] == report.assignments["r2"]
    assert "burn_through" in report.insufficient_support_classes


def test_conflict_resolution_and_empty_label_audit() -> None:
    empty_unverified = audit_label_completeness("x1", "gazprom_radiographs", has_label_file=True, annotations_count=0)
    assert empty_unverified.allow_as_negative is False
    assert empty_unverified.label_status == "UNVERIFIED_EMPTY"

    winner, has_conflict, note = resolve_group_conflicts(
        [
            {"record_id": "a", "source": "roboflow_vrait", "annotations": [{"canonical": "defect_unspecified", "bbox": [0, 0, 1, 1]}]},
            {"record_id": "b", "source": "gazprom_radiographs", "annotations": [{"canonical": "gas_pore", "bbox": [0, 0, 1, 1]}]},
        ],
        source_priority=["gazprom_radiographs", "roboflow_vrait"],
        policy="source_priority",
    )
    assert has_conflict is True
    assert winner is not None and winner["source"] == "gazprom_radiographs"
    assert "gazprom_radiographs" in note


def test_directory_dataops_end_to_end(tmp_path: Path) -> None:
    imgs = tmp_path / "imgs"
    lbls = tmp_path / "lbls"
    out = tmp_path / "out"
    imgs.mkdir()
    lbls.mkdir()

    xray = np.full((64, 64), 110, dtype=np.uint8)
    xray[20:40, :] = 180
    Image.fromarray(xray).save(imgs / "rad_1.png")
    Image.fromarray(xray).save(imgs / "rad_1_dup.png")

    color = np.zeros((64, 64, 3), dtype=np.uint8)
    color[:, :, 0], color[:, :, 1], color[:, :, 2] = 210, 90, 30
    Image.fromarray(color).save(imgs / "surface_photo.png")

    (lbls / "rad_1.txt").write_text("crack 0.5 0.5 0.2 0.1\n", encoding="utf-8")
    (lbls / "rad_1_dup.txt").write_text("crack 0.5 0.5 0.2 0.1\n", encoding="utf-8")

    summary = run_directory_audit(imgs, lbls, out, source_name="unit_test_src")
    assert summary["total_images_scanned"] == 3
    assert summary["rk_radiographs_count"] == 2
    assert summary["vik_rgb_quarantined_count"] == 1
    assert summary["dedup_groups"] == 1
    assert summary["cross_split_group_leaks"] == 0
