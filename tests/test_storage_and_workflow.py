"""Тесты SQLite WAL хранилища: Паспорт стыка, HITL-ревизии, feedback и неизменяемые версии отчётов."""

from __future__ import annotations

from pathlib import Path

from heimdall_core.profiles import load_enterprise_profile
from heimdall_core.schemas import (
    CalibrationInfo,
    DefectMetricsMM,
    DetectionItem,
    HeimdallAnalysisResult,
    NDTMethod,
    NormativeEvaluation,
    QAGateResult,
    ReviewDecision,
    SignatureStatus,
    StudyStatus,
    Verdict,
    WeldContext,
)
from heimdall_core.storage import HeimdallDatabase


def test_joint_passport_hitl_feedback_and_immutable_versions(tmp_path: Path) -> None:
    db = HeimdallDatabase(tmp_path / "heimdall_test.db")
    profile = load_enterprise_profile()

    _, joint_id = db.upsert_object_and_joint(
        object_name="Трубопровод № 3",
        joint_number="12-А",
        wall_thickness_t_mm=12.0,
        pipe_diameter_od_mm=325.0,
    )

    study_rk = db.create_study(
        joint_id=joint_id,
        method=NDTMethod.RK,
        profile_id=profile.profile_id,
        asset_uri="/local/0427.tif",
        asset_sha256="abc123",
        file_format="TIFF",
        bit_depth=16,
    )
    _study_vik = db.create_study(
        joint_id=joint_id,
        method=NDTMethod.VIK,
        profile_id=profile.profile_id,
        asset_uri="/local/0427_vik.jpg",
        asset_sha256="def456",
        file_format="JPG",
        bit_depth=8,
    )

    job = db.claim_next_job()
    assert job is not None and job["study_id"] == study_rk

    det = DetectionItem(
        defect_id="det_01",
        gost_code="4021",
        canonical_class="root_lack_of_penetration",
        display_name_ru="Возможный непровар",
        confidence=0.64,
        metrics_mm=DefectMetricsMM(length_mm=8.2, width_mm=0.7),
    )
    res = HeimdallAnalysisResult(
        study_id=study_rk,
        scan_or_image_id="0427.tif",
        method=NDTMethod.RK,
        context=WeldContext(object_name="Трубопровод № 3", joint_number="12-А", wall_thickness_t_mm=12.0),
        qa_gate=QAGateResult(applicable_standard="ГОСТ ISO 17636-2-2017"),
        calibration=CalibrationInfo(bit_depth_original=16),
        detections=[det],
        normative_evaluation=NormativeEvaluation(verdict=Verdict.REJECT, requires_engineer_review=True),
    )
    db.save_analysis_result(res, target_status=StudyStatus.NEEDS_REVIEW, job_id=job["job_id"])

    # HITL-проверка участка (экран 03-defect-review)
    updated_det = db.apply_detection_review(
        study_id=study_rk,
        defect_id="det_01",
        decision=ReviewDecision.CONFIRMED,
        actor="Инженер контроля",
        corrected_metrics_mm={"length_mm": 8.5},
        comment="Участок проверен вручную.",
    )
    assert updated_det.review_decision == ReviewDecision.CONFIRMED
    assert updated_det.metrics_mm.length_mm == 8.5

    # Неизменяемые версии заключений (экраны 05, 06)
    v1 = db.save_report_version(
        study_id=study_rk,
        final_verdict=Verdict.REJECT,
        executor_name="Инженер контроля",
        profile_snapshot=profile.model_dump(mode="json"),
        frozen_payload={"verdict": "REJECT"},
    )
    v2 = db.save_report_version(
        study_id=study_rk,
        final_verdict=Verdict.RECONTROL,
        executor_name="Старший дефектоскопист",
        profile_snapshot=profile.model_dump(mode="json"),
        frozen_payload={"verdict": "RECONTROL"},
    )

    versions = db.list_report_versions(study_rk)
    assert [v.version for v in versions] == [1, 2]
    assert versions[0].final_verdict == Verdict.REJECT
    assert versions[0].signature_status == SignatureStatus.UNSIGNED
    assert versions[1].final_verdict == Verdict.RECONTROL

    # Проверка Паспорта стыка (объединяет РК + ВИК)
    passport = db.get_joint_passport(joint_id)
    assert passport.joint_number == "12-А"
    assert {s["method"] for s in passport.studies} == {"RK", "VIK"}
