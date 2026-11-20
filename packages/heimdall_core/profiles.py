"""Загрузка и валидация декларативных профилей предприятия (EnterpriseProfile)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


class TriageConfig(BaseModel):
    """Пороги калибровки уверенности и пограничной маршрутизации."""

    borderline_margin_ratio: float = Field(default=0.20, ge=0.0, le=0.5)
    critical_low_confidence: float = Field(default=0.25, ge=0.0, le=1.0)
    critical_high_confidence: float = Field(default=0.75, ge=0.0, le=1.0)
    standard_low_confidence: float = Field(default=0.35, ge=0.0, le=1.0)
    standard_high_confidence: float = Field(default=0.80, ge=0.0, le=1.0)
    temperature: float = Field(default=1.0, gt=0.0)


class VIKLevelRules(BaseModel):
    """Допуски ВИК для конкретного уровня качества (B, C, D) ГОСТ Р ИСО 5817."""

    zero_tolerance_codes: list[str] = Field(default_factory=list)
    undercut_501: dict[str, float]
    excess_weld_502: dict[str, float]
    misalignment_507: dict[str, float]
    crater_2024: dict[str, Any]


class VIKProfileConfig(BaseModel):
    """Конфигурация нормативной оценки ВИК."""

    standard: str = "ГОСТ Р ИСО 5817-2021 / РД 03-606-03"
    default_quality_level: str = "B"
    require_manual_depth_for_2d: bool = True
    rules_by_level: dict[str, VIKLevelRules]


class RKQualityClassRules(BaseModel):
    """Допуски РК для класса сварного соединения 1..7 (ГОСТ 23055-78)."""

    zero_tolerance_codes: list[str] = Field(default_factory=list)
    lop_allowed_max_ratio_s: float = 0.0
    max_pore_diameter_ratio_s: float
    max_pore_diameter_abs_mm: float
    max_area_pct_100mm: float
    max_inclusion_length_mm: float


class RKProfileConfig(BaseModel):
    """Конфигурация нормативной оценки и Quality Gate для РК."""

    standard: str = "ГОСТ 23055-78 / ГОСТ 32569-2013 / ГОСТ ISO 17636-2-2017"
    qa_gate: dict[str, Any] = Field(default_factory=dict)
    evaluation_window_mm: float = 100.0
    default_quality_class: int = 3
    chain_distance_factor_d: float = 3.0
    classes: dict[int, RKQualityClassRules]


class UZKCategoryRules(BaseModel):
    """Допуски УЗК по категории трубопровода (ГОСТ Р 55724 / ГОСТ 32569)."""

    zero_tolerance_codes: list[str] = Field(default_factory=list)
    max_dac_exceed_db: float = 0.0
    max_slag_length_mm: float = 15.0
    max_lof_length_mm: float | None = None
    max_equivalent_area_sq_mm_by_thickness: list[dict[str, float]] = Field(default_factory=list)


class UZKProfileConfig(BaseModel):
    """Конфигурация нормативной оценки УЗК."""

    standard: str = "ГОСТ Р 55724-2013 / ГОСТ 32569-2013"
    default_pipeline_category: str = "Category_I"
    drop_db_sizing: float = 6.0
    categories: dict[str, UZKCategoryRules]


class EnterpriseProfile(BaseModel):
    """Версионируемый профиль критериев оценки предприятия."""

    schema_version: str = "heimdall.profile.v1"
    profile_id: str
    name: str
    description: str = ""
    updated_by: str = "Администратор НК"
    triage: TriageConfig = Field(default_factory=TriageConfig)
    vik: VIKProfileConfig
    rk: RKProfileConfig
    uzk: UZKProfileConfig


def default_profile_path() -> Path:
    """Возвращает путь к профилю предприятия по умолчанию."""
    return Path(__file__).resolve().parents[2] / "configs" / "profiles" / "refinery_default.yaml"


def load_enterprise_profile(path: str | Path | None = None) -> EnterpriseProfile:
    """Загружает и валидирует YAML-файл профиля предприятия."""
    target = Path(path) if path is not None else default_profile_path()
    with target.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return EnterpriseProfile.model_validate(raw)
