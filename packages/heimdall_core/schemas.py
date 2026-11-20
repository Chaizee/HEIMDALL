"""Унифицированные доменные модели и контракты данных платформы HEIMDALL."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


def utc_now() -> datetime:
    """Возвращает текущее UTC-время с часовым поясом."""
    return datetime.now(timezone.utc)


class NDTMethod(str, Enum):
    """Физический метод неразрушающего контроля."""

    VIK = "VIK"
    RK = "RK"
    UZK = "UZK"


class StudyStatus(str, Enum):
    """Жизненный цикл исследования в интерфейсе HEIMDALL."""

    UPLOADED = "UPLOADED"
    QUEUED = "QUEUED"
    ANALYZING = "ANALYZING"
    QA_FAILED = "QA_FAILED"
    RETAKE_REQUESTED = "RETAKE_REQUESTED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    READY_FOR_REPORT = "READY_FOR_REPORT"
    CONFIRMED = "CONFIRMED"
    ARCHIVED = "ARCHIVED"


class TriageState(str, Enum):
    """Состояние маршрутизации обнаруженного показания для HITL."""

    AUTO_FLAGGED = "AUTO_FLAGGED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    ACCEPTABLE = "ACCEPTABLE"


class ReviewDecision(str, Enum):
    """Решение дефектоскописта на экране проверки участка."""

    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    REJECTED_FP = "REJECTED_FP"
    MODIFIED = "MODIFIED"


class Verdict(str, Enum):
    """Итоговое нормативное суждение по шву или снимку."""

    ACCEPT = "ACCEPT"
    REJECT = "REJECT"
    RECONTROL = "RECONTROL"
    QA_REJECTED = "QA_REJECTED"


class SignatureStatus(str, Enum):
    """Статус электронной подписи сохранённого заключения."""

    UNSIGNED = "UNSIGNED"
    SIGNED = "SIGNED"


class QACheckStatus(str, Enum):
    """Статус отдельной проверки входного аудита."""

    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"


class QAGateStatus(str, Enum):
    """Общий итог входного Quality Gate."""

    PASS = "PASS"
    NEEDS_CONFIRMATION = "NEEDS_CONFIRMATION"
    FAIL = "FAIL"


class DefectRole(str, Enum):
    """Роль аннотации в иерархической таксономии данных."""

    DEFECT = "defect"
    QUALITY_REFERENCE = "quality_reference"
    NORMAL_REGION = "normal_region"
    ARTIFACT_IGNORE = "artifact_ignore"
    GENERIC_DEFECT = "generic_defect"
    MIXED_DEFECT = "mixed_defect"
    UNRESOLVED = "unresolved"


class DefectSuperclass(str, Enum):
    """Физический суперкласс дефекта (Уровень 1 иерархии)."""

    PLANAR_CRITICAL = "planar_critical"
    VOLUMETRIC_PORE = "volumetric_pore"
    INCLUSION = "inclusion"
    SURFACE_GEOMETRY = "surface_geometry"
    GENERIC_DEFECT = "generic_defect"


class VIKCaptureMode(str, Enum):
    """Режим съёмки ВИК: 2D планиметрия или 3D профилометрия."""

    MODE_2D_RGB = "MODE_2D_RGB"
    MODE_3D_PROFILE = "MODE_3D_PROFILE"


class DepthMeasurementStatus(str, Enum):
    """Статус достоверности измерения глубины/высоты дефекта."""

    MEASURED_3D = "MEASURED_3D"
    MANUAL_USHS3 = "MANUAL_USHS3"
    REQUIRES_MANUAL_USHS3_INPUT = "REQUIRES_MANUAL_USHS3_INPUT"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class WeldContext(BaseModel):
    """Метаданные объекта контроля, стыка и выбранного профиля оценки."""

    model_config = ConfigDict(extra="ignore")

    object_name: str = "Объект не указан"
    joint_number: str = "Стык б/н"
    material: str = "Сталь"
    wall_thickness_t_mm: float = Field(gt=0.0)
    pipe_diameter_od_mm: float | None = Field(default=None, gt=0.0)
    bevel_type: str = "V-bevel"
    pipeline_category: str = "Category_I"
    enterprise_profile_id: str = "refinery_default_v1"
    target_quality_level: str = "B"
    target_quality_class: int = Field(default=3, ge=1, le=7)
    weld_width_mm: float | None = Field(default=None, gt=0.0)
    weld_seam_length_mm: float | None = Field(default=None, gt=0.0)


class QACheckItem(BaseModel):
    """Единичная проверка входного аудита снимка/скана."""

    code: str
    status: QACheckStatus
    value: Any = None
    required: Any = None
    detail: str = ""


class QAGateResult(BaseModel):
    """Результат входного аудита качества (Quality Gate)."""

    applicable_standard: str
    status: QAGateStatus = QAGateStatus.PASS
    engineer_confirmed: bool = False
    checks: list[QACheckItem] = Field(default_factory=list)


class CalibrationInfo(BaseModel):
    """Сведения о калибровке масштаба и разрядности данных."""

    scale_px_per_mm: float | None = Field(default=None, gt=0.0)
    scale_source: str = "unknown"
    bit_depth_original: int | None = None
    depth_measurable: bool = False
    warnings: list[str] = Field(default_factory=list)


class CanvasGeometry(BaseModel):
    """Координаты отображения на рабочей области интерфейса."""

    bbox_px: list[float] | None = None
    polygon_px: list[list[float]] | None = None
    scan_window: dict[str, float] | None = None


class DefectMetricsMM(BaseModel):
    """Физические размеры и акустические характеристики показания."""

    x_start: float | None = None
    x_end: float | None = None
    x_center: float | None = None
    y_transverse_offset_mm: float | None = None
    length_mm: float | None = Field(default=None, ge=0.0)
    width_mm: float | None = Field(default=None, ge=0.0)
    depth_z_mm: float | None = Field(default=None, ge=0.0)
    height_delta_h_mm: float | None = Field(default=None, ge=0.0)
    diameter_mm: float | None = Field(default=None, ge=0.0)
    equivalent_area_sq_mm: float | None = Field(default=None, ge=0.0)
    max_amplitude_db_above_dac: float | None = None
    depth_status: DepthMeasurementStatus = DepthMeasurementStatus.NOT_APPLICABLE


class DetectionItem(BaseModel):
    """Единичный обнаруженный дефект или спорный участок."""

    defect_id: str
    gost_code: str | None = None
    canonical_class: str
    superclass: DefectSuperclass | None = None
    display_name_ru: str
    zone: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    calibrated_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    triage_state: TriageState = TriageState.NEEDS_REVIEW
    review_decision: ReviewDecision = ReviewDecision.PENDING
    geometry_canvas: CanvasGeometry = Field(default_factory=CanvasGeometry)
    metrics_mm: DefectMetricsMM = Field(default_factory=DefectMetricsMM)
    normative_item_verdict: str = "NEEDS_EVALUATION"
    reviewer_comment: str = ""
    triage_reasons: list[str] = Field(default_factory=list)
    requires_hitl_disambiguation: bool = False


class NormativeEvaluation(BaseModel):
    """Нормативная оценка годности соединения по профилю/ГОСТ."""

    applicable_standards: list[str] = Field(default_factory=list)
    profile_id: str = "refinery_default_v1"
    verdict: Verdict = Verdict.RECONTROL
    assigned_quality_class: int | None = None
    requires_engineer_review: bool = False
    reasons: list[str] = Field(default_factory=list)
    metrics_summary: dict[str, Any] = Field(default_factory=dict)


class HeimdallAnalysisResult(BaseModel):
    """Единый канонический результат работы любого модуля НК в HEIMDALL."""

    schema_version: str = "heimdall.result.v1"
    study_id: str
    scan_or_image_id: str
    method: NDTMethod
    context: WeldContext
    qa_gate: QAGateResult
    calibration: CalibrationInfo
    detections: list[DetectionItem] = Field(default_factory=list)
    normative_evaluation: NormativeEvaluation
    method_specific: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)


class JointPassport(BaseModel):
    """Паспорт сварного стыка, объединяющий исследования ВИК, РК и УЗК."""

    joint_id: str
    object_id: str
    object_name: str
    joint_number: str
    material: str
    wall_thickness_t_mm: float
    pipe_diameter_od_mm: float | None = None
    bevel_type: str = "V-bevel"
    studies: list[dict[str, Any]] = Field(default_factory=list)


class FeedbackSample(BaseModel):
    """Структурированная запись правки инженера для цикла калибровки и дообучения."""

    feedback_id: str
    study_id: str
    defect_id: str
    method: NDTMethod
    ai_canonical_class: str
    ai_confidence: float
    engineer_decision: ReviewDecision
    corrected_canonical_class: str | None = None
    corrected_metrics_mm: dict[str, Any] = Field(default_factory=dict)
    comment: str = ""
    created_at: datetime = Field(default_factory=utc_now)


class ImmutableReportSnapshot(BaseModel):
    """Неизменяемая версия сохранённого заключения (экран 06-report-saved)."""

    report_id: str
    study_id: str
    version: int = Field(ge=1)
    final_verdict: Verdict
    executor_name: str
    signature_status: SignatureStatus = SignatureStatus.UNSIGNED
    asset_sha256: str
    profile_snapshot: dict[str, Any]
    frozen_payload: dict[str, Any]
    pdf_path: str | None = None
    saved_at: datetime = Field(default_factory=utc_now)
