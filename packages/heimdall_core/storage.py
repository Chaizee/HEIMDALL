"""Локальное хранилище SQLite WAL: паспорт стыка, очередь задач, HITL-ревизии и версионные отчёты."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from heimdall_core.schemas import (
    DetectionItem,
    FeedbackSample,
    HeimdallAnalysisResult,
    ImmutableReportSnapshot,
    JointPassport,
    NDTMethod,
    ReviewDecision,
    SignatureStatus,
    StudyStatus,
    Verdict,
    utc_now,
)

_SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS objects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    pipeline_category TEXT NOT NULL DEFAULT 'Category_I',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS joints (
    id TEXT PRIMARY KEY,
    object_id TEXT NOT NULL REFERENCES objects(id) ON DELETE CASCADE,
    joint_number TEXT NOT NULL,
    material TEXT NOT NULL,
    wall_thickness_t_mm REAL NOT NULL,
    pipe_diameter_od_mm REAL,
    bevel_type TEXT NOT NULL DEFAULT 'V-bevel',
    created_at TEXT NOT NULL,
    UNIQUE(object_id, joint_number)
);

CREATE TABLE IF NOT EXISTS studies (
    id TEXT PRIMARY KEY,
    joint_id TEXT NOT NULL REFERENCES joints(id) ON DELETE CASCADE,
    method TEXT NOT NULL,
    status TEXT NOT NULL,
    progress_pct INTEGER NOT NULL DEFAULT 0,
    profile_id TEXT NOT NULL,
    quality_level TEXT NOT NULL DEFAULT 'B',
    quality_class INTEGER NOT NULL DEFAULT 3,
    latest_result_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS media_assets (
    id TEXT PRIMARY KEY,
    study_id TEXT NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
    uri TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    file_format TEXT NOT NULL,
    bit_depth INTEGER,
    raw_metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS qa_assessments (
    id TEXT PRIMARY KEY,
    study_id TEXT NOT NULL UNIQUE REFERENCES studies(id) ON DELETE CASCADE,
    acceptable INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    engineer_override TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS detections (
    id TEXT PRIMARY KEY,
    study_id TEXT NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
    gost_code TEXT,
    canonical_class TEXT NOT NULL,
    display_name_ru TEXT NOT NULL,
    zone TEXT,
    confidence REAL NOT NULL,
    triage_state TEXT NOT NULL,
    review_decision TEXT NOT NULL,
    geometry_json TEXT NOT NULL,
    metrics_json TEXT NOT NULL,
    normative_item_verdict TEXT NOT NULL,
    reviewer_comment TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inspection_reports (
    id TEXT PRIMARY KEY,
    study_id TEXT NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    final_verdict TEXT NOT NULL,
    executor_name TEXT NOT NULL,
    signature_status TEXT NOT NULL,
    asset_sha256 TEXT NOT NULL,
    profile_snapshot_json TEXT NOT NULL,
    frozen_payload_json TEXT NOT NULL,
    pdf_path TEXT,
    saved_at TEXT NOT NULL,
    UNIQUE(study_id, version)
);

CREATE TABLE IF NOT EXISTS feedback_events (
    id TEXT PRIMARY KEY,
    study_id TEXT NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
    defect_id TEXT NOT NULL,
    method TEXT NOT NULL,
    ai_canonical_class TEXT NOT NULL,
    ai_confidence REAL NOT NULL,
    engineer_decision TEXT NOT NULL,
    corrected_canonical_class TEXT,
    corrected_metrics_json TEXT NOT NULL,
    comment TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    id TEXT PRIMARY KEY,
    study_id TEXT NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    study_id TEXT NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    progress_pct INTEGER NOT NULL DEFAULT 0,
    message TEXT NOT NULL DEFAULT '',
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def _iso_now() -> str:
    return utc_now().isoformat()


class HeimdallDatabase:
    """Транзакционная обёртка над SQLite WAL для офлайн-платформы HEIMDALL."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)

    def upsert_object_and_joint(
        self,
        object_name: str,
        joint_number: str,
        wall_thickness_t_mm: float,
        material: str = "Сталь",
        pipe_diameter_od_mm: float | None = None,
        bevel_type: str = "V-bevel",
        pipeline_category: str = "Category_I",
    ) -> tuple[str, str]:
        """Создаёт или находит объект контроля и сварной стык."""
        now = _iso_now()
        with self._connect() as conn:
            row = conn.execute("SELECT id FROM objects WHERE name = ?", (object_name,)).fetchone()
            if row:
                object_id = row["id"]
            else:
                object_id = f"obj_{uuid.uuid4().hex[:12]}"
                conn.execute(
                    "INSERT INTO objects(id, name, pipeline_category, created_at) VALUES (?, ?, ?, ?)",
                    (object_id, object_name, pipeline_category, now),
                )

            jrow = conn.execute(
                "SELECT id FROM joints WHERE object_id = ? AND joint_number = ?",
                (object_id, joint_number),
            ).fetchone()
            if jrow:
                joint_id = jrow["id"]
            else:
                joint_id = f"jnt_{uuid.uuid4().hex[:12]}"
                conn.execute(
                    """
                    INSERT INTO joints(id, object_id, joint_number, material, wall_thickness_t_mm,
                                       pipe_diameter_od_mm, bevel_type, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (joint_id, object_id, joint_number, material, wall_thickness_t_mm, pipe_diameter_od_mm, bevel_type, now),
                )
        return object_id, joint_id

    def create_study(
        self,
        joint_id: str,
        method: NDTMethod,
        profile_id: str,
        asset_uri: str,
        asset_sha256: str,
        file_format: str,
        bit_depth: int | None = None,
        quality_level: str = "B",
        quality_class: int = 3,
        study_id: str | None = None,
    ) -> str:
        """Регистрирует новое исследование и исходный файл, ставит его в очередь."""
        sid = study_id or f"std_{uuid.uuid4().hex[:12]}"
        aid = f"ast_{uuid.uuid4().hex[:12]}"
        jid = f"job_{uuid.uuid4().hex[:12]}"
        now = _iso_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO studies(id, joint_id, method, status, progress_pct, profile_id,
                                    quality_level, quality_class, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (sid, joint_id, method.value, StudyStatus.QUEUED.value, 0, profile_id, quality_level, quality_class, now, now),
            )
            conn.execute(
                """
                INSERT INTO media_assets(id, study_id, uri, sha256, file_format, bit_depth)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (aid, sid, asset_uri, asset_sha256, file_format, bit_depth),
            )
            conn.execute(
                "INSERT INTO jobs(id, study_id, status, progress_pct, created_at, updated_at) VALUES (?, ?, 'QUEUED', 0, ?, ?)",
                (jid, sid, now, now),
            )
            self._log_audit(conn, sid, "STUDY_CREATED", "system", {"method": method.value, "asset_sha256": asset_sha256})
        return sid

    def claim_next_job(self) -> dict[str, Any] | None:
        """Атомарно забирает следующую задачу из локальной очереди."""
        now = _iso_now()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, study_id FROM jobs WHERE status = 'QUEUED' ORDER BY created_at ASC LIMIT 1"
            ).fetchone()
            if not row:
                return None
            conn.execute(
                "UPDATE jobs SET status = 'RUNNING', progress_pct = 5, updated_at = ? WHERE id = ?",
                (now, row["id"]),
            )
            conn.execute(
                "UPDATE studies SET status = ?, progress_pct = 5, updated_at = ? WHERE id = ?",
                (StudyStatus.ANALYZING.value, now, row["study_id"]),
            )
            return {"job_id": row["id"], "study_id": row["study_id"]}

    def update_job_progress(self, job_id: str, study_id: str, progress_pct: int, message: str = "") -> None:
        now = _iso_now()
        pct = max(0, min(100, progress_pct))
        with self._connect() as conn:
            conn.execute(
                "UPDATE jobs SET progress_pct = ?, message = ?, updated_at = ? WHERE id = ?",
                (pct, message, now, job_id),
            )
            conn.execute(
                "UPDATE studies SET progress_pct = ?, updated_at = ? WHERE id = ?",
                (pct, now, study_id),
            )

    def save_analysis_result(
        self,
        result: HeimdallAnalysisResult,
        target_status: StudyStatus,
        job_id: str | None = None,
    ) -> None:
        """Сохраняет результаты анализа, QA-аудит и список обнаруженных участков."""
        now = _iso_now()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE studies
                SET status = ?, progress_pct = 100, latest_result_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (target_status.value, result.model_dump_json(), now, result.study_id),
            )
            qa_id = f"qa_{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO qa_assessments(id, study_id, acceptable, payload_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(study_id) DO UPDATE SET
                    acceptable = excluded.acceptable,
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (qa_id, result.study_id, 1 if result.qa_gate.status.value != "FAIL" else 0, result.qa_gate.model_dump_json(), now),
            )
            conn.execute("DELETE FROM detections WHERE study_id = ?", (result.study_id,))
            for det in result.detections:
                conn.execute(
                    """
                    INSERT INTO detections(id, study_id, gost_code, canonical_class, display_name_ru, zone,
                                           confidence, triage_state, review_decision, geometry_json, metrics_json,
                                           normative_item_verdict, reviewer_comment, payload_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        det.defect_id,
                        result.study_id,
                        det.gost_code,
                        det.canonical_class,
                        det.display_name_ru,
                        det.zone,
                        det.confidence,
                        det.triage_state.value,
                        det.review_decision.value,
                        det.geometry_canvas.model_dump_json(),
                        det.metrics_mm.model_dump_json(),
                        det.normative_item_verdict,
                        det.reviewer_comment,
                        det.model_dump_json(),
                    ),
                )
            if job_id:
                conn.execute(
                    "UPDATE jobs SET status = 'COMPLETED', progress_pct = 100, updated_at = ? WHERE id = ?",
                    (now, job_id),
                )
            self._log_audit(conn, result.study_id, "ANALYSIS_COMPLETED", "engine", {"status": target_status.value})

    def apply_detection_review(
        self,
        study_id: str,
        defect_id: str,
        decision: ReviewDecision,
        actor: str,
        corrected_canonical_class: str | None = None,
        corrected_gost_code: str | None = None,
        corrected_metrics_mm: dict[str, Any] | None = None,
        comment: str = "",
    ) -> DetectionItem:
        """Фиксирует решение инженера по участку и пишет feedback-событие."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM detections WHERE study_id = ? AND id = ?",
                (study_id, defect_id),
            ).fetchone()
            if not row:
                raise KeyError(f"Detection {defect_id} not found in study {study_id}")
            det = DetectionItem.model_validate_json(row["payload_json"])
            study_row = conn.execute("SELECT method FROM studies WHERE id = ?", (study_id,)).fetchone()
            method = NDTMethod(study_row["method"])

            ai_class = det.canonical_class
            ai_conf = det.confidence

            det.review_decision = decision
            det.reviewer_comment = comment
            if corrected_canonical_class:
                det.canonical_class = corrected_canonical_class
                det.requires_hitl_disambiguation = False
            if corrected_gost_code:
                det.gost_code = corrected_gost_code
            if corrected_metrics_mm:
                updated_metrics = det.metrics_mm.model_dump()
                updated_metrics.update(corrected_metrics_mm)
                det.metrics_mm = det.metrics_mm.model_validate(updated_metrics)

            conn.execute(
                """
                UPDATE detections
                SET gost_code = ?, canonical_class = ?, review_decision = ?,
                    metrics_json = ?, reviewer_comment = ?, payload_json = ?
                WHERE study_id = ? AND id = ?
                """,
                (
                    det.gost_code,
                    det.canonical_class,
                    det.review_decision.value,
                    det.metrics_mm.model_dump_json(),
                    det.reviewer_comment,
                    det.model_dump_json(),
                    study_id,
                    defect_id,
                ),
            )

            fb = FeedbackSample(
                feedback_id=f"fb_{uuid.uuid4().hex[:12]}",
                study_id=study_id,
                defect_id=defect_id,
                method=method,
                ai_canonical_class=ai_class,
                ai_confidence=ai_conf,
                engineer_decision=decision,
                corrected_canonical_class=corrected_canonical_class,
                corrected_metrics_mm=corrected_metrics_mm or {},
                comment=comment,
            )
            conn.execute(
                """
                INSERT INTO feedback_events(id, study_id, defect_id, method, ai_canonical_class, ai_confidence,
                                            engineer_decision, corrected_canonical_class, corrected_metrics_json,
                                            comment, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fb.feedback_id,
                    fb.study_id,
                    fb.defect_id,
                    fb.method.value,
                    fb.ai_canonical_class,
                    fb.ai_confidence,
                    fb.engineer_decision.value,
                    fb.corrected_canonical_class,
                    json.dumps(fb.corrected_metrics_mm, ensure_ascii=False),
                    fb.comment,
                    fb.created_at.isoformat(),
                ),
            )
            self._log_audit(conn, study_id, "DETECTION_REVIEWED", actor, {"defect_id": defect_id, "decision": decision.value})
        return det

    def save_report_version(
        self,
        study_id: str,
        final_verdict: Verdict,
        executor_name: str,
        profile_snapshot: dict[str, Any],
        frozen_payload: dict[str, Any],
        pdf_path: str | None = None,
    ) -> ImmutableReportSnapshot:
        """Создаёт неизменяемую версию заключения (v1, v2, ...) без перезаписи предыдущих."""
        now = utc_now()
        with self._connect() as conn:
            asset = conn.execute("SELECT sha256 FROM media_assets WHERE study_id = ? LIMIT 1", (study_id,)).fetchone()
            asset_sha = asset["sha256"] if asset else ""
            ver_row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS max_ver FROM inspection_reports WHERE study_id = ?",
                (study_id,),
            ).fetchone()
            next_version = int(ver_row["max_ver"]) + 1
            report_id = f"rep_{uuid.uuid4().hex[:12]}"
            snap = ImmutableReportSnapshot(
                report_id=report_id,
                study_id=study_id,
                version=next_version,
                final_verdict=final_verdict,
                executor_name=executor_name,
                signature_status=SignatureStatus.UNSIGNED,
                asset_sha256=asset_sha,
                profile_snapshot=profile_snapshot,
                frozen_payload=frozen_payload,
                pdf_path=pdf_path,
                saved_at=now,
            )
            conn.execute(
                """
                INSERT INTO inspection_reports(id, study_id, version, final_verdict, executor_name,
                                               signature_status, asset_sha256, profile_snapshot_json,
                                               frozen_payload_json, pdf_path, saved_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snap.report_id,
                    snap.study_id,
                    snap.version,
                    snap.final_verdict.value,
                    snap.executor_name,
                    snap.signature_status.value,
                    snap.asset_sha256,
                    json.dumps(snap.profile_snapshot, ensure_ascii=False),
                    json.dumps(snap.frozen_payload, ensure_ascii=False),
                    snap.pdf_path,
                    snap.saved_at.isoformat(),
                ),
            )
            conn.execute(
                "UPDATE studies SET status = ?, updated_at = ? WHERE id = ?",
                (StudyStatus.CONFIRMED.value, now.isoformat(), study_id),
            )
            self._log_audit(conn, study_id, "REPORT_SAVED", executor_name, {"version": next_version, "verdict": final_verdict.value})
        return snap

    def list_report_versions(self, study_id: str) -> list[ImmutableReportSnapshot]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM inspection_reports WHERE study_id = ? ORDER BY version ASC",
                (study_id,),
            ).fetchall()
            return [
                ImmutableReportSnapshot(
                    report_id=r["id"],
                    study_id=r["study_id"],
                    version=r["version"],
                    final_verdict=Verdict(r["final_verdict"]),
                    executor_name=r["executor_name"],
                    signature_status=SignatureStatus(r["signature_status"]),
                    asset_sha256=r["asset_sha256"],
                    profile_snapshot=json.loads(r["profile_snapshot_json"]),
                    frozen_payload=json.loads(r["frozen_payload_json"]),
                    pdf_path=r["pdf_path"],
                    saved_at=r["saved_at"],
                )
                for r in rows
            ]

    def get_joint_passport(self, joint_id: str) -> JointPassport:
        """Возвращает сводный паспорт стыка со всеми связанными исследованиями ВИК/РК/УЗК."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT j.*, o.name AS object_name
                FROM joints j
                JOIN objects o ON o.id = j.object_id
                WHERE j.id = ?
                """,
                (joint_id,),
            ).fetchone()
            if not row:
                raise KeyError(f"Joint {joint_id} not found")
            studies = conn.execute(
                "SELECT id, method, status, progress_pct, profile_id, quality_level, quality_class, created_at FROM studies WHERE joint_id = ? ORDER BY created_at ASC",
                (joint_id,),
            ).fetchall()
            return JointPassport(
                joint_id=row["id"],
                object_id=row["object_id"],
                object_name=row["object_name"],
                joint_number=row["joint_number"],
                material=row["material"],
                wall_thickness_t_mm=row["wall_thickness_t_mm"],
                pipe_diameter_od_mm=row["pipe_diameter_od_mm"],
                bevel_type=row["bevel_type"],
                studies=[dict(s) for s in studies],
            )

    def _log_audit(
        self,
        conn: sqlite3.Connection,
        study_id: str,
        event_type: str,
        actor: str,
        payload: dict[str, Any],
    ) -> None:
        conn.execute(
            "INSERT INTO audit_events(id, study_id, event_type, actor, payload_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (f"aud_{uuid.uuid4().hex[:12]}", study_id, event_type, actor, json.dumps(payload, ensure_ascii=False), _iso_now()),
        )
