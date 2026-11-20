"""Разрешение конфликтов разметки в группах дубликатов и аудит пустых/отсутствующих аннотаций."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class EmptyLabelAudit:
    """Классификация статуса аннотации для пустых или отсутствующих файлов разметки."""

    record_id: str
    source: str
    label_status: str  # LABELED | VERIFIED_NEGATIVE | UNVERIFIED_EMPTY | MISSING_LABEL
    allow_as_negative: bool


def audit_label_completeness(
    record_id: str,
    source: str,
    has_label_file: bool,
    annotations_count: int,
    verified_negative_sources: set[str] | None = None,
) -> EmptyLabelAudit:
    """Не позволяет автоматически считать пустые или отсутствующие TXT отрицательными примерами."""
    verified = verified_negative_sources or set()
    if not has_label_file:
        return EmptyLabelAudit(
            record_id=record_id,
            source=source,
            label_status="MISSING_LABEL",
            allow_as_negative=False,
        )
    if annotations_count > 0:
        return EmptyLabelAudit(
            record_id=record_id,
            source=source,
            label_status="LABELED",
            allow_as_negative=False,
        )
    if source in verified:
        return EmptyLabelAudit(
            record_id=record_id,
            source=source,
            label_status="VERIFIED_NEGATIVE",
            allow_as_negative=True,
        )
    return EmptyLabelAudit(
        record_id=record_id,
        source=source,
        label_status="UNVERIFIED_EMPTY",
        allow_as_negative=False,
    )


def _annotation_signature(anns: list[dict[str, Any]]) -> tuple[tuple[str, tuple[float, ...]], ...]:
    sig = []
    for a in anns:
        cls_name = str(a.get("canonical", a.get("class", "")))
        bbox = tuple(round(float(v), 3) for v in a.get("bbox", []))
        sig.append((cls_name, bbox))
    return tuple(sorted(sig))


def resolve_group_conflicts(
    group_records: list[dict[str, Any]],
    source_priority: list[str],
    policy: str = "source_priority",
) -> tuple[dict[str, Any] | None, bool, str]:
    """Разрешает группу дубликатов. Возвращает (выбранная_запись, has_conflict, resolution_note)."""
    if not group_records:
        return None, False, "empty_group"
    if len(group_records) == 1:
        return group_records[0], False, "unique"

    signatures = {_annotation_signature(r.get("annotations", [])) for r in group_records}
    has_conflict = len(signatures) > 1

    if not has_conflict:
        # Выбираем запись из наиболее надёжного источника
        rank = {src: idx for idx, src in enumerate(source_priority)}
        winner = min(group_records, key=lambda r: rank.get(r.get("source", ""), 999))
        return winner, False, "identical_duplicates_collapsed"

    if policy == "quarantine":
        return None, True, "conflict_quarantined_for_review"

    if policy == "source_priority":
        rank = {src: idx for idx, src in enumerate(source_priority)}
        # При равенстве приоритета предпочитаем непустую разметку
        winner = min(
            group_records,
            key=lambda r: (rank.get(r.get("source", ""), 999), 0 if r.get("annotations") else 1),
        )
        return winner, True, f"resolved_by_source_priority:{winner.get('source')}"

    raise ValueError(f"Unsupported conflict resolution policy: {policy}")
