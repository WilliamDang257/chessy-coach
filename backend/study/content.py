"""Nạp bài học từ ``assets/study``.

Bài chỉ được phát hành khi hash nội dung khớp cả ``verified.json`` (máy đã kiểm) và ``reviews.json`` (người đã
duyệt); sửa nội dung là hash đổi và bài trở lại thành nháp. ``drafts=True`` (chạy ``--dev``) nạp cả bài nháp.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from backend.core.config import APP_ROOT
from backend.study.models import TOPICS, Exercise, Lesson

log = logging.getLogger(__name__)
DEFAULT_DIR = APP_ROOT / "assets" / "study"
VERIFIED = "verified.json"
REVIEWS = "reviews.json"

Status = Literal["approved", "draft"]


def content_hash(raw: dict[str, Any]) -> str:
    """SHA-256 của nội dung chuẩn hóa: đổi định dạng file không làm mất trạng thái duyệt."""
    text = json.dumps(raw, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def read_index(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    data: dict[str, dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return data


def lesson_files(directory: Path) -> list[Path]:
    return [p for topic in TOPICS for p in sorted((directory / topic).glob("*.json"))]


@dataclass(frozen=True)
class Loaded:
    lesson: Lesson
    status: Status
    checked: dict[str, str]  # bài tập -> tablebase / stockfish / theory / review


@dataclass
class StudyLibrary:
    lessons: dict[str, Loaded] = field(default_factory=dict)

    @classmethod
    def load(cls, directory: Path = DEFAULT_DIR, *, drafts: bool = False) -> StudyLibrary:
        verified = read_index(directory / VERIFIED)
        reviews = read_index(directory / REVIEWS)
        found: list[Loaded] = []
        for path in lesson_files(directory):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                lesson = Lesson.model_validate(raw)
            except ValueError, ValidationError:
                log.exception("study_lesson_invalid", extra={"lesson_file": path.name})
                continue
            digest = content_hash(raw)
            check = verified.get(lesson.id, {})
            checked = check.get("hash") == digest
            approved = checked and reviews.get(lesson.id, {}).get("hash") == digest
            if approved or drafts:
                found.append(
                    Loaded(lesson, "approved" if approved else "draft", check["checks"] if checked else {})
                )
        found.sort(key=lambda x: (TOPICS.index(x.lesson.topic), x.lesson.order, x.lesson.id))
        return cls({x.lesson.id: x for x in found})

    def exercise(self, exercise_id: str) -> tuple[Lesson, Exercise] | None:
        """``exercise_id`` = ``<lesson_id>.<tên bài>``."""
        lesson_id, _, name = exercise_id.partition(".")
        loaded = self.lessons.get(lesson_id)
        if loaded is None:
            return None
        return next(((loaded.lesson, e) for e in loaded.lesson.exercises if e.id == name), None)


def full_id(lesson: Lesson, exercise: Exercise) -> str:
    return f"{lesson.id}.{exercise.id}"
