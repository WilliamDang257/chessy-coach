"""Điểm và trạng thái học, suy ra hoàn toàn từ ``study_attempts`` (trừ mốc ``completed_at``).

- Bài tập: lấy điểm lần làm gần nhất (1 đúng ngay, 0.5 thử lại hoặc xem gợi ý, 0 sai hoặc xem đáp án).
- Bài học 0–100: trung bình có trọng số theo dạng bài, bài chưa làm tính 0.
- "Đã vững": đủ điểm và lần làm gần nhất của mọi bài cốt lõi là đúng ngay, sau khi học xong ít nhất
  ``study.mastery_days`` ngày. Ôn sai thì tự mất trạng thái này.

Điểm này không quy ra Elo và không ảnh hưởng ``theme_ratings``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from backend.core.config import StudyConfig
from backend.study.models import Lesson

State = Literal["new", "learning", "completed", "mastered"]


@dataclass(frozen=True)
class Attempt:
    exercise_id: str
    score: float
    at: datetime


@dataclass(frozen=True)
class Progress:
    score: int
    done: int
    total: int
    state: State

    def to_json(self) -> dict[str, Any]:
        return {"score": self.score, "done": self.done, "total": self.total, "state": self.state}


def attempt_score(*, correct: bool, tries: int, hint: bool) -> float:
    if not correct:
        return 0.0
    return 1.0 if tries <= 1 and not hint else 0.5


def lesson_score(lesson: Lesson, latest: Mapping[str, Attempt], cfg: StudyConfig) -> int:
    total = earned = 0.0
    for e in lesson.exercises:
        weight: float = getattr(cfg.weights, e.type)
        total += weight
        found = latest.get(f"{lesson.id}.{e.id}")
        earned += weight * (found.score if found else 0.0)
    return round(100 * earned / total)


def lesson_progress(
    lesson: Lesson, latest: Mapping[str, Attempt], completed_at: datetime | None, cfg: StudyConfig
) -> Progress:
    done = sum(f"{lesson.id}.{e.id}" in latest for e in lesson.exercises)
    total = len(lesson.exercises)
    score = lesson_score(lesson, latest, cfg)
    state: State = "new" if done == 0 else "learning"
    if done == total and completed_at is not None:
        state = "completed"
        since = completed_at + timedelta(days=cfg.mastery_days)
        keys = [latest[f"{lesson.id}.{e.id}"] for e in lesson.exercises if e.key]
        if score >= cfg.mastery_score and all(a.score == 1 and a.at >= since for a in keys):
            state = "mastered"
    return Progress(score, done, total, state)


def topic_summary(topic: str, progress: Iterable[Progress]) -> dict[str, Any]:
    """Openings chỉ tính các bài đã bắt đầu: không bắt người dùng học mọi khai cuộc."""
    items = list(progress)
    counted = [p for p in items if p.state != "new"] if topic == "openings" else items
    return {
        "topic": topic,
        "score": round(sum(p.score for p in counted) / len(counted)) if counted else 0,
        "lessons": len(items),
        "started": sum(p.state != "new" for p in items),
        "completed": sum(p.state in ("completed", "mastered") for p in items),
        "mastered": sum(p.state == "mastered" for p in items),
    }
