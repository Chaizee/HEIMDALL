"""Локальный оркестратор FastAPI платформы HEIMDALL (каркас под экраны 00–06)."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from heimdall_core.profiles import load_enterprise_profile
from heimdall_core.schemas import NDTMethod, QAGateStatus, ReviewDecision, StudyStatus, Verdict, WeldContext
from heimdall_core.storage import HeimdallDatabase
from modules.rk.src.engine import RKEngine
from modules.uzk.src.engine import UZKEngine
from modules.vik.src.engine import VIKEngine


class CreateStudyRequest(BaseModel):
    object_name: str
    joint_number: str
    method: NDTMethod
    asset_path: str
    wall_thickness_t_mm: float
    material: str = "Сталь"
    pipe_diameter_od_mm: float | None = None
    quality_level: str = "B"
    quality_class: int = 3


class ReviewDetectionRequest(BaseModel):
    decision: ReviewDecision
    actor: str = "Инженер контроля"
    corrected_canonical_class: str | None = None
    corrected_gost_code: str | None = None
    corrected_metrics_mm: dict[str, Any] | None = None
    comment: str = ""


class SaveReportRequest(BaseModel):
    final_verdict: Verdict
    executor_name: str


def create_app(db_path: str | Path = "heimdall.db") -> FastAPI:
    """Создаёт локальное FastAPI-приложение HEIMDALL без внешних зависимостей от сети."""
    app = FastAPI(title="HEIMDALL Offline NDT Core", version="0.1.0")
    db = HeimdallDatabase(db_path)
    profile = load_enterprise_profile()
    engines = {
        NDTMethod.VIK: VIKEngine(),
        NDTMethod.RK: RKEngine(),
        NDTMethod.UZK: UZKEngine(),
    }

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "mode": "OFFLINE", "profile_id": profile.profile_id}

    @app.post("/studies")
    def create_study(req: CreateStudyRequest) -> dict[str, str]:
        asset = Path(req.asset_path)
        if not asset.exists():
            raise HTTPException(status_code=404, detail=f"Asset not found: {asset}")
        sha256 = hashlib.sha256(asset.read_bytes()).hexdigest()
        _, joint_id = db.upsert_object_and_joint(
            object_name=req.object_name,
            joint_number=req.joint_number,
            wall_thickness_t_mm=req.wall_thickness_t_mm,
            material=req.material,
            pipe_diameter_od_mm=req.pipe_diameter_od_mm,
        )
        study_id = db.create_study(
            joint_id=joint_id,
            method=req.method,
            profile_id=profile.profile_id,
            asset_uri=str(asset),
            asset_sha256=sha256,
            file_format=asset.suffix.lstrip(".").upper(),
            quality_level=req.quality_level,
            quality_class=req.quality_class,
        )
        return {"study_id": study_id, "joint_id": joint_id}

    @app.post("/jobs/run-next")
    def run_next_job() -> dict[str, Any]:
        job = db.claim_next_job()
        if not job:
            return {"status": "IDLE"}
        # Минимальный синхронный прогон одного задания очереди
        with db._connect() as conn:  # noqa: SLF001
            srow = conn.execute(
                """
                SELECT s.*, j.joint_number, j.material, j.wall_thickness_t_mm, j.pipe_diameter_od_mm,
                       j.bevel_type, o.name AS object_name, o.pipeline_category, m.uri
                FROM studies s
                JOIN joints j ON j.id = s.joint_id
                JOIN objects o ON o.id = j.object_id
                JOIN media_assets m ON m.study_id = s.id
                WHERE s.id = ?
                """,
                (job["study_id"],),
            ).fetchone()
        method = NDTMethod(srow["method"])
        ctx = WeldContext(
            object_name=srow["object_name"],
            joint_number=srow["joint_number"],
            material=srow["material"],
            wall_thickness_t_mm=srow["wall_thickness_t_mm"],
            pipe_diameter_od_mm=srow["pipe_diameter_od_mm"],
            bevel_type=srow["bevel_type"],
            pipeline_category=srow["pipeline_category"],
            enterprise_profile_id=srow["profile_id"],
            target_quality_level=srow["quality_level"],
            target_quality_class=srow["quality_class"],
        )
        res = engines[method].run(
            srow["uri"],
            ctx,
            profile,
            study_id=job["study_id"],
            progress_cb=lambda pct, msg: db.update_job_progress(job["job_id"], job["study_id"], pct, msg),
        )
        if res.qa_gate.status == QAGateStatus.FAIL:
            target_status = StudyStatus.QA_FAILED
        elif res.normative_evaluation.requires_engineer_review:
            target_status = StudyStatus.NEEDS_REVIEW
        else:
            target_status = StudyStatus.READY_FOR_REPORT
        db.save_analysis_result(res, target_status=target_status, job_id=job["job_id"])
        return {"study_id": job["study_id"], "status": target_status.value}

    @app.patch("/studies/{study_id}/detections/{defect_id}/review")
    def review_detection(study_id: str, defect_id: str, req: ReviewDetectionRequest) -> dict[str, Any]:
        det = db.apply_detection_review(
            study_id=study_id,
            defect_id=defect_id,
            decision=req.decision,
            actor=req.actor,
            corrected_canonical_class=req.corrected_canonical_class,
            corrected_gost_code=req.corrected_gost_code,
            corrected_metrics_mm=req.corrected_metrics_mm,
            comment=req.comment,
        )
        return det.model_dump(mode="json")

    @app.post("/studies/{study_id}/reports/confirm")
    def save_report(study_id: str, req: SaveReportRequest) -> dict[str, Any]:
        snap = db.save_report_version(
            study_id=study_id,
            final_verdict=req.final_verdict,
            executor_name=req.executor_name,
            profile_snapshot=profile.model_dump(mode="json"),
            frozen_payload={"study_id": study_id, "final_verdict": req.final_verdict.value},
        )
        return snap.model_dump(mode="json")

    @app.get("/joints/{joint_id}/passport")
    def joint_passport(joint_id: str) -> dict[str, Any]:
        return db.get_joint_passport(joint_id).model_dump(mode="json")

    return app
