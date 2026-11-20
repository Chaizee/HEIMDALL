"""Иерархическая таксономия классов дефектов (ГОСТ Р ИСО 6520-1) и аудит маппинга источников."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from heimdall_core.schemas import DefectRole, DefectSuperclass


@dataclass(frozen=True)
class TaxonomyResolution:
    """Результат сопоставления исходной метки датасета с иерархией HEIMDALL."""

    canonical: str
    role: DefectRole
    superclass: DefectSuperclass | None
    gost_code: str | None
    display_name_ru: str
    requires_hitl_disambiguation: bool = False
    pretrain_only: bool = False


_RAW_ALIASES: dict[str, str] = {
    "пора": "gas_pore",
    "poro": "gas_pore",
    "gas_pore": "gas_pore",
    "пористость": "porosity",
    "porosity": "porosity",
    "трещина": "crack",
    "crack": "crack",
    "fisura": "crack",
    "несплавление": "lack_of_fusion",
    "lack_of_fusion": "lack_of_fusion",
    "непровар корня": "root_lack_of_penetration",
    "root_lack_of_penetration": "root_lack_of_penetration",
    "lack of penetration": "lack_of_penetration",
    "lact of penetration": "lack_of_penetration",
    "lack_of_penetration": "lack_of_penetration",
    "lop - under fill": "lop_or_underfill",
    "lop_or_underfill": "lop_or_underfill",
    "подрез": "undercut",
    "undercut": "undercut",
    "прожог": "burn_through",
    "burn_through": "burn_through",
    "шлак": "slag_inclusion",
    "slag": "slag_inclusion",
    "slag_inclusion": "slag_inclusion",
    "включение": "inclusion_unspecified",
    "inclusion_unspecified": "inclusion_unspecified",
    "tig inclusion": "tig_inclusion_unspecified",
    "tig_inclusion_unspecified": "tig_inclusion_unspecified",
    "утяжина": "shrinkage_unspecified",
    "shrinkage_unspecified": "shrinkage_unspecified",
    "брызги": "spatter",
    "spatter": "spatter",
    "эталон 1": "iqi_1",
    "iqi_1": "iqi_1",
    "эталон 2": "iqi_2",
    "iqi_2": "iqi_2",
    "эталон 3": "iqi_3",
    "iqi_3": "iqi_3",
    "defect": "defect_unspecified",
    "weld defects": "defect_unspecified",
    "welding-defects": "defect_unspecified",
    "segmentation": "defect_unspecified",
    "defect_unspecified": "defect_unspecified",
    "no-defect": "normal_region",
    "good welding": "normal_region",
    "normal_region": "normal_region",
    "ff": "ff_unspecified",
    "ff_unspecified": "ff_unspecified",
    "cluster": "cluster_unspecified",
    "cluster_unspecified": "cluster_unspecified",
}


def default_taxonomy_path() -> Path:
    return Path(__file__).resolve().parents[1] / "configs" / "taxonomies" / "gost_6520_1.yaml"


class TaxonomyRegistry:
    """Реестр иерархической таксономии классов дефектов."""

    def __init__(self, taxonomy_path: str | Path | None = None) -> None:
        path = Path(taxonomy_path) if taxonomy_path else default_taxonomy_path()
        with path.open("r", encoding="utf-8") as fh:
            raw = yaml.safe_load(fh)
        self.categories: dict[str, dict[str, Any]] = raw["canonical_categories"]
        self.source_priority: list[str] = list(raw.get("source_reliability_priority", []))

    def resolve(
        self,
        canonical_or_raw: str | None,
        fallback_canonical: str | None = None,
    ) -> TaxonomyResolution:
        """Разрешает каноническое имя или сырую метку в структурированную запись таксономии."""
        key = (canonical_or_raw or "").strip().lower()
        canonical = key if key in self.categories else _RAW_ALIASES.get(key)
        if not canonical and fallback_canonical and fallback_canonical in self.categories:
            canonical = fallback_canonical
        if not canonical:
            return TaxonomyResolution(
                canonical=canonical_or_raw or "unresolved",
                role=DefectRole.UNRESOLVED,
                superclass=None,
                gost_code=None,
                display_name_ru="Неустановленный класс",
                requires_hitl_disambiguation=True,
            )

        meta = self.categories[canonical]
        sc_raw = meta.get("superclass")
        return TaxonomyResolution(
            canonical=canonical,
            role=DefectRole(meta["role"]),
            superclass=DefectSuperclass(sc_raw) if sc_raw else None,
            gost_code=str(meta["gost_code"]) if meta.get("gost_code") else None,
            display_name_ru=str(meta.get("display_name_ru", canonical)),
            requires_hitl_disambiguation=bool(meta.get("requires_hitl_disambiguation", False)),
            pretrain_only=bool(meta.get("pretrain_only", False)),
        )


def audit_class_mapping_json(
    mapping_json_path: str | Path,
    taxonomy_path: str | Path | None = None,
) -> dict[str, Any]:
    """Проверяет существующий class_mapping.json из отчёта Приоритета 1 по иерархической таксономии."""
    reg = TaxonomyRegistry(taxonomy_path)
    with Path(mapping_json_path).open("r", encoding="utf-8") as fh:
        entries = json.load(fh)

    role_counts: dict[str, int] = {}
    superclass_counts: dict[str, int] = {}
    unmapped: list[dict[str, Any]] = []
    resolved_rows: list[dict[str, Any]] = []

    for item in entries:
        res = reg.resolve(item.get("canonical"), fallback_canonical=item.get("original_name"))
        role_counts[res.role.value] = role_counts.get(res.role.value, 0) + 1
        sc_key = res.superclass.value if res.superclass else "none"
        superclass_counts[sc_key] = superclass_counts.get(sc_key, 0) + 1
        if res.canonical not in reg.categories:
            unmapped.append(item)
        resolved_rows.append(
            {
                "source": item.get("source"),
                "original_name": item.get("original_name"),
                "canonical": res.canonical,
                "role": res.role.value,
                "superclass": sc_key,
                "gost_code": res.gost_code,
            }
        )

    return {
        "total_mappings": len(entries),
        "role_counts": role_counts,
        "superclass_counts": superclass_counts,
        "unmapped_count": len(unmapped),
        "unmapped": unmapped,
        "resolved": resolved_rows,
    }
