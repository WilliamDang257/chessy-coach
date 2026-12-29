"""Chọn bài học nên học tiếp, bằng quy tắc (không dùng LLM).

``ưu tiên = mức cần × (1 − điểm bài / 100) × độ hợp trình``; mức cần gộp các tín hiệu áp dụng cho bài
(mức yếu × độ tin cậy) theo ``1 − Π(1 − x)``. Thiếu tín hiệu thì bổ sung bằng lộ trình cơ bản.
"""

from __future__ import annotations

import math
import sqlite3
from datetime import UTC, datetime
from typing import Any

from backend.core.config import AppConfig
from backend.goals.gap import Benchmarks
from backend.study.content import StudyLibrary
from backend.study.models import TOPICS, Lesson
from backend.study.scoring import Progress
from backend.study.service import iso, progress_all
from backend.study.signals import Evidence, Signal, collect

MAX_REASONS = 2


def _level_fit(lesson: Lesson, elo: int | None, cfg: AppConfig) -> float:
    if elo is None:
        return 1.0
    low, high = cfg.study.levels[lesson.level - 1]
    return 1.0 if low <= elo < high else cfg.study.level_misfit


def _first_unmet(lesson: Lesson, library: StudyLibrary, progress: dict[str, Progress]) -> Lesson:
    """Bài cần học trước (đệ quy) mà người dùng chưa học xong; không có thì chính bài này."""
    seen = {lesson.id}
    current = lesson
    while True:
        unmet = next(
            (
                r
                for r in current.requires
                if r in library.lessons and r not in seen and progress[r].state in ("new", "learning")
            ),
            None,
        )
        if unmet is None:
            return current
        seen.add(unmet)
        current = library.lessons[unmet].lesson


def rank(
    evidence: Evidence,
    library: StudyLibrary,
    progress: dict[str, Progress],
    dismissed: set[str],
    cfg: AppConfig,
    limit: int,
) -> dict[str, Any]:
    s = cfg.study
    scored: list[tuple[float, Lesson, Lesson, list[Signal]]] = []
    for x in library.lessons.values():
        les = x.lesson
        if progress[les.id].state == "mastered" or les.id in dismissed:
            continue
        found = sorted((g for g in evidence.signals if g.applies(les)), key=lambda g: -g.strength)
        need = 1 - math.prod(1 - g.strength for g in found)
        if need < s.min_need:
            continue
        priority = need * (1 - progress[les.id].score / 100) * _level_fit(les, evidence.elo, cfg)
        if priority > 0:
            scored.append((priority, les, _first_unmet(les, library, progress), found[:MAX_REASONS]))
    scored.sort(key=lambda t: (-t[0], TOPICS.index(t[1].topic), t[1].order))

    items: list[dict[str, Any]] = []
    per_topic = dict.fromkeys(TOPICS, 0)

    def add(les: Lesson, reasons: list[dict[str, Any]], before: Lesson | None, priority: float) -> None:
        if (
            len(items) >= limit
            or per_topic[les.topic] >= s.recommend_per_topic
            or les.id in dismissed
            or any(i["lesson_id"] == les.id for i in items)
        ):
            return
        per_topic[les.topic] += 1
        items.append(
            {
                "lesson_id": les.id,
                "topic": les.topic,
                "level": les.level,
                "title": les.title.model_dump(),
                "progress": progress[les.id].to_json(),
                "priority": round(priority, 3),
                "prerequisite_for": before.title.model_dump() if before else None,
                "reasons": reasons,
            }
        )

    for priority, target, first, found in scored:
        add(first, [g.to_json() for g in found], target if first is not target else None, priority)
    personalized = bool(items)

    # Lộ trình cơ bản: lần lượt mỗi chủ đề một bài chưa học xong, theo thứ tự soạn.
    path = {
        t: [
            x.lesson
            for x in library.lessons.values()
            if x.lesson.topic == t and progress[x.lesson.id].state in ("new", "learning")
        ]
        for t in TOPICS
    }
    while any(path.values()) and len(items) < limit:
        for t in TOPICS:
            if path[t]:
                add(path[t].pop(0), [{"kind": "path", "examples": []}], None, 0.0)
    return {"personalized": personalized, "games": evidence.games, "items": items}


def recommendations(
    conn: sqlite3.Connection,
    cfg: AppConfig,
    benchmarks: Benchmarks,
    library: StudyLibrary,
    *,
    limit: int | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    at = iso(now or datetime.now(UTC))
    dismissed = {
        r[0] for r in conn.execute("SELECT lesson_id FROM study_lessons WHERE dismissed_until > ?", (at,))
    }
    return rank(
        collect(conn, cfg, benchmarks, library),
        library,
        progress_all(conn, cfg, library),
        dismissed,
        cfg,
        limit or cfg.study.recommend_count,
    )
