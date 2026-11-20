"""Стратифицированное групповое разбиение (GroupKFold) без межисточниковых и копийных утечек."""

from __future__ import annotations

import random
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class DatasetRecord:
    """Подготовленная запись датасета после очистки модальности и дедупликации."""

    record_id: str
    source: str
    leakage_group_id: str
    classes: list[str]
    image_path: str = ""


@dataclass
class SplitAuditReport:
    """Аудит качества разбиения: баланс классов, источников и проверка утечек."""

    assignments: dict[str, str]
    split_counts: dict[str, int]
    cross_split_group_leaks: int
    per_class_counts: dict[str, dict[str, int]]
    per_source_counts: dict[str, dict[str, int]]
    insufficient_support_classes: list[str] = field(default_factory=list)


def build_leakage_free_splits(
    records: list[DatasetRecord],
    ratios: tuple[float, float, float] = (0.70, 0.15, 0.15),
    seed: int = 42,
    min_class_support: int = 15,
) -> SplitAuditReport:
    """Разбивает выборку строго по leakage_group_id с защитой редких классов и учётом источников."""
    if not abs(sum(ratios) - 1.0) < 1e-6:
        raise ValueError("Split ratios must sum to 1.0")

    split_names = ("train", "val", "test")
    groups: dict[str, list[DatasetRecord]] = defaultdict(list)
    total_class_counts: dict[str, int] = defaultdict(int)
    for rec in records:
        groups[rec.leakage_group_id].append(rec)
        for cls in set(rec.classes):
            total_class_counts[cls] += 1

    # Сортируем группы: сначала группы с самыми редкими классами (чтобы гарантировать их распределение)
    rng = random.Random(seed)
    group_items = list(groups.items())
    rng.shuffle(group_items)

    def _rarest_count(recs: list[DatasetRecord]) -> int:
        cls_in_grp = {c for r in recs for c in r.classes}
        if not cls_in_grp:
            return 10**9
        return min(total_class_counts[c] for c in cls_in_grp)

    group_items.sort(key=lambda item: (_rarest_count(item[1]), -len(item[1])))

    target_total = len(records)
    target_sizes = {name: ratio * target_total for name, ratio in zip(split_names, ratios)}
    split_sizes = {name: 0 for name in split_names}
    per_class_counts: dict[str, dict[str, int]] = defaultdict(lambda: {n: 0 for n in split_names})
    per_source_counts: dict[str, dict[str, int]] = defaultdict(lambda: {n: 0 for n in split_names})
    assignments: dict[str, str] = {}

    for _gid, grp_recs in group_items:
        grp_classes = [c for r in grp_recs for c in set(r.classes)]
        best_split = split_names[0]
        best_score = float("inf")

        for idx, sname in enumerate(split_names):
            ratio = ratios[idx]
            size_penalty = (split_sizes[sname] + len(grp_recs)) / max(target_sizes[sname], 1.0)
            class_penalty = 0.0
            for cls in grp_classes:
                desired = max(total_class_counts[cls] * ratio, 0.5)
                class_penalty += (per_class_counts[cls][sname] + 1.0) / desired
            score = size_penalty + 2.0 * class_penalty
            if score < best_score:
                best_score = score
                best_split = sname

        for rec in grp_recs:
            assignments[rec.record_id] = best_split
            split_sizes[best_split] += 1
            per_source_counts[rec.source][best_split] += 1
            for cls in set(rec.classes):
                per_class_counts[cls][best_split] += 1

    # Самопроверка отсутствия межисточниковых/копийных утечек
    group_to_splits: dict[str, set[str]] = defaultdict(set)
    for rec in records:
        group_to_splits[rec.leakage_group_id].add(assignments[rec.record_id])
    leaks = sum(1 for splits in group_to_splits.values() if len(splits) > 1)

    insufficient = sorted(cls for cls, cnt in total_class_counts.items() if cnt < min_class_support)
    return SplitAuditReport(
        assignments=assignments,
        split_counts=split_sizes,
        cross_split_group_leaks=leaks,
        per_class_counts=dict(per_class_counts),
        per_source_counts=dict(per_source_counts),
        insufficient_support_classes=insufficient,
    )
