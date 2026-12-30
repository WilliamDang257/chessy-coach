"""Tiến độ Study: ghi lượt làm, lịch ôn FSRS (``study_cards``), dữ liệu cho trang Study."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import chess
from fsrs import Rating, Scheduler

from backend.core.config import AppConfig, ReviewConfig
from backend.core.errors import AppError
from backend.endgame.tablebase import Result
from backend.profile.cards import next_schedule
from backend.study.content import Loaded, StudyLibrary, full_id
from backend.study.grading import line_lead, san_line
from backend.study.models import (
    TOPICS,
    ChoiceExercise,
    Exercise,
    Lesson,
    LineExercise,
    PlayoutExercise,
    Section,
)
from backend.study.openings import opening_info
from backend.study.scoring import (
    Attempt,
    Progress,
    attempt_score,
    lesson_progress,
    lesson_score,
    topic_summary,
)

Source = Literal["lesson", "review"]
HISTORY_WEEKS = 8
_FSRS = ("due", "state", "step", "stability", "difficulty", "last_review")


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def find_exercise(library: StudyLibrary, exercise_id: str) -> tuple[Lesson, Exercise]:
    found = library.exercise(exercise_id)
    if found is None:
        raise AppError("exercise_not_found", f"Không có bài tập {exercise_id}", status=404)
    return found


def find_lesson(library: StudyLibrary, lesson_id: str) -> Loaded:
    loaded = library.lessons.get(lesson_id)
    if loaded is None:
        raise AppError("lesson_not_found", f"Không có bài học {lesson_id}", status=404)
    return loaded


# --- nội dung gửi cho giao diện (không kèm đáp án) ---------------------------------------------------------


def _steps(fen: str | None, moves: str) -> list[dict[str, str]]:
    board = chess.Board(fen) if fen else chess.Board()
    out = []
    for move in san_line(moves, board):
        san = board.san(move)
        board.push(move)
        out.append({"uci": move.uci(), "san": san, "fen": board.fen()})
    return out


def _outcome(fen: str, result: Result | None) -> str | None:
    """Kết quả của bên đi ở ``fen`` đổi thành "white" / "black" / "draw"."""
    if result is None or result == "draw":
        return result
    return "white" if (chess.Board(fen).turn == chess.WHITE) == (result == "win") else "black"


def _cover(les: Lesson) -> dict[str, Any]:
    """Thế cờ minh họa của bài: cuối ``overview.moves``, không có thì thế cờ của phần giảng đầu tiên."""
    if les.overview.moves:
        board = chess.Board()
        for san in les.overview.moves.split():
            board.push_san(san)
        fen: str | None = board.fen()
    else:
        fen = next((s.fen for s in les.sections if s.fen), None)
    orientation = next((s.orientation for s in les.sections if s.fen or s.moves), "white")
    return {"fen": fen, "orientation": orientation}


def _overview_json(les: Lesson) -> dict[str, Any]:
    return les.overview.model_dump(exclude={"moves"}) | _cover(les)


def _section_json(s: Section) -> dict[str, Any]:
    steps: list[dict[str, Any]] = [dict(x) for x in _steps(s.fen, s.moves)]
    for n, note in s.notes.items():
        steps[n - 1]["note"] = note.model_dump()
    return {
        "title": s.title.model_dump(),
        "body": s.body.model_dump(),
        "fen": s.fen or (chess.STARTING_FEN if s.moves else None),
        "steps": steps,
        "orientation": s.orientation,
        "branches": [
            {
                "moves": [b.moves.split()[0], *b.also],
                "outcome": _outcome(s.fen, b.result),
                "body": b.body.model_dump(),
                "steps": _steps(s.fen, b.moves),
            }
            for b in s.branches
            if s.fen
        ],
        "asides": [
            {
                "kind": a.kind,
                "title": a.title.model_dump(),
                "body": a.body.model_dump(),
                "sources": [{"title": x.title, "url": x.url} for x in a.sources],
            }
            for a in s.asides
        ],
    }


def exercise_json(loaded: Loaded, e: Exercise) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": full_id(loaded.lesson, e),
        "lesson_id": loaded.lesson.id,
        "type": e.type,
        "key": e.key,
        "prompt": e.prompt.model_dump(),
        "hint": e.hint.model_dump() if e.hint else None,
        "checked": loaded.checked.get(e.id),
    }
    if isinstance(e, LineExercise):
        lead = line_lead(e)
        out |= {"fen": chess.STARTING_FEN, "side": e.color, "name": e.name, "lead": lead}
        out["user_moves"] = (len(e.moves.split()) + (e.color == "white")) // 2
        return out
    out["fen"] = e.fen
    if e.fen:
        out["side"] = "white" if chess.Board(e.fen).turn == chess.WHITE else "black"
    if isinstance(e, ChoiceExercise):
        out["choices"] = [{"id": c.id, "text": c.text.model_dump()} for c in e.choices]
    if isinstance(e, PlayoutExercise):
        out |= {"goal": e.goal, "finish": e.finish, "max_moves": e.max_moves}
    return out


# --- đọc tiến độ --------------------------------------------------------------------------------------------


def _attempts(conn: sqlite3.Connection) -> list[Attempt]:
    rows = conn.execute("SELECT exercise_id, score, attempted_at FROM study_attempts ORDER BY id")
    return [Attempt(r["exercise_id"], r["score"], parse_iso(r["attempted_at"])) for r in rows]


def _completed(conn: sqlite3.Connection) -> dict[str, datetime]:
    rows = conn.execute("SELECT lesson_id, completed_at FROM study_lessons WHERE completed_at IS NOT NULL")
    return {r["lesson_id"]: parse_iso(r["completed_at"]) for r in rows}


def progress_all(conn: sqlite3.Connection, cfg: AppConfig, library: StudyLibrary) -> dict[str, Progress]:
    latest = {a.exercise_id: a for a in _attempts(conn)}
    completed = _completed(conn)
    return {
        lid: lesson_progress(x.lesson, latest, completed.get(lid), cfg.study)
        for lid, x in library.lessons.items()
    }


def _due_ids(conn: sqlite3.Connection, library: StudyLibrary, now: datetime) -> list[str]:
    rows = conn.execute(
        "SELECT exercise_id FROM study_cards WHERE due <= ? ORDER BY due, id", (iso(now),)
    ).fetchall()
    return [r["exercise_id"] for r in rows if library.exercise(r["exercise_id"]) is not None]


def due_exercises(
    conn: sqlite3.Connection, cfg: AppConfig, library: StudyLibrary, now: datetime | None = None
) -> dict[str, Any]:
    ids = _due_ids(conn, library, now or datetime.now(UTC))
    out = []
    for eid in ids[: cfg.study.due_limit]:
        lesson, e = find_exercise(library, eid)
        out.append(exercise_json(library.lessons[lesson.id], e) | {"lesson_title": lesson.title.model_dump()})
    return {"due_count": len(ids), "exercises": out}


def _history(
    cfg: AppConfig, library: StudyLibrary, attempts: list[Attempt], now: datetime
) -> list[dict[str, Any]]:
    """Điểm từng chủ đề vào cuối mỗi tuần trong ``HISTORY_WEEKS`` tuần gần nhất."""
    if not attempts:
        return []
    out = []
    for back in range(HISTORY_WEEKS - 1, -1, -1):
        at = now - timedelta(weeks=back)
        latest = {a.exercise_id: a for a in attempts if a.at <= at}
        if not latest:
            continue
        point: dict[str, Any] = {"date": at.date().isoformat()}
        for topic in TOPICS:
            lessons = [x.lesson for x in library.lessons.values() if x.lesson.topic == topic]
            scores = [
                lesson_score(les, latest, cfg.study)
                for les in lessons
                if topic != "openings" or any(full_id(les, e) in latest for e in les.exercises)
            ]
            point[topic] = round(sum(scores) / len(scores)) if scores else 0
        out.append(point)
    return out


def activity(conn: sqlite3.Connection, now: datetime) -> dict[str, Any]:
    """Bài tập và thời gian 7 ngày qua, tỷ lệ ôn đúng 30 ngày qua."""
    week = conn.execute(
        "SELECT COUNT(DISTINCT exercise_id), COALESCE(SUM(seconds), 0) FROM study_attempts"
        " WHERE attempted_at >= ?",
        (iso(now - timedelta(days=7)),),
    ).fetchone()
    review = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(score = 1), 0) FROM study_attempts"
        " WHERE source = 'review' AND attempted_at >= ?",
        (iso(now - timedelta(days=30)),),
    ).fetchone()
    return {
        "week_exercises": week[0],
        "week_minutes": round(week[1] / 60),
        "reviews": review[0],
        "review_rate": round(review[1] / review[0], 2) if review[0] else None,
    }


def summary(
    conn: sqlite3.Connection,
    cfg: AppConfig,
    library: StudyLibrary,
    *,
    repertoire_times: dict[str, int],
    impact: dict[str, dict[str, Any]],
    now: datetime | None = None,
) -> dict[str, Any]:
    at = now or datetime.now(UTC)
    progress = progress_all(conn, cfg, library)
    due = _due_ids(conn, library, at)
    due_lessons = {eid.partition(".")[0] for eid in due}
    lessons: list[dict[str, Any]] = []
    for lid, x in library.lessons.items():
        les = x.lesson
        lessons.append(
            {
                "id": lid,
                "topic": les.topic,
                "level": les.level,
                "order": les.order,
                "title": les.title.model_dump(),
                "intro": les.intro.model_dump(),
                "draft": x.status == "draft",
                "openings": [o.model_dump() for o in les.signals.openings],
                "opening": opening_info(les),
                "repertoire_times": repertoire_times.get(lid, 0),
                "progress": progress[lid].to_json() | {"needs_review": lid in due_lessons},
                "impact": impact.get(lid),
                "cover": _cover(les),
            }
        )
    lessons = _grouped(lessons)
    return {
        "topics": [
            topic_summary(t, [progress[lid] for lid, x in library.lessons.items() if x.lesson.topic == t])
            for t in TOPICS
        ],
        "lessons": lessons,
        "due_count": len(due),
        "activity": activity(conn, at),
        "history": _history(cfg, library, _attempts(conn), at),
        "mastery": {"score": cfg.study.mastery_score, "days": cfg.study.mastery_days},
    }


def _grouped(lessons: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Theo chủ đề; bài khai cuộc cùng họ đứng liền nhau, họ người dùng hay chơi lên đầu."""
    times: dict[str, int] = {}
    first: dict[str, int] = {}
    for d in lessons:
        group = (d["opening"] or {}).get("group") or d["id"]
        times[group] = times.get(group, 0) + d["repertoire_times"]
        first[group] = min(first.get(group, d["order"]), d["order"])

    def key(d: dict[str, Any]) -> tuple[int, int, int, str, int]:
        group = (d["opening"] or {}).get("group") or d["id"]
        return TOPICS.index(d["topic"]), -times[group], first[group], group, d["order"]

    return sorted(lessons, key=key)


def lesson_view(
    conn: sqlite3.Connection, cfg: AppConfig, library: StudyLibrary, lesson_id: str
) -> dict[str, Any]:
    x = find_lesson(library, lesson_id)
    les = x.lesson
    latest = {a.exercise_id: a.score for a in _attempts(conn)}
    return {
        "id": les.id,
        "topic": les.topic,
        "level": les.level,
        "title": les.title.model_dump(),
        "intro": les.intro.model_dump(),
        "overview": _overview_json(les),
        "sources": les.sources,
        "draft": x.status == "draft",
        "requires": [
            {"id": r, "title": library.lessons[r].lesson.title.model_dump()}
            for r in les.requires
            if r in library.lessons
        ],
        "sections": [_section_json(s) for s in les.sections],
        "exercises": [
            exercise_json(x, e) | {"last_score": latest.get(full_id(les, e))} for e in les.exercises
        ],
        "progress": progress_all(conn, cfg, library)[lesson_id].to_json(),
    }


# --- ghi tiến độ --------------------------------------------------------------------------------------------


def _scheduler(cfg: ReviewConfig) -> Scheduler:
    """Không có bước "học lại sau vài phút": người học vừa đọc lời giải, lần ôn đầu tính bằng ngày."""
    return Scheduler(
        desired_retention=cfg.desired_retention,
        enable_fuzzing=cfg.enable_fuzzing,
        learning_steps=(),
        relearning_steps=(),
    )


def _review_card(
    conn: sqlite3.Connection, cfg: AppConfig, exercise_id: str, grade: Rating, at: datetime
) -> None:
    conn.execute(
        "INSERT INTO study_cards (exercise_id, lesson_id, due) VALUES (?, ?, ?)"
        " ON CONFLICT (exercise_id) DO NOTHING",
        (exercise_id, exercise_id.partition(".")[0], iso(at)),
    )
    row = conn.execute("SELECT * FROM study_cards WHERE exercise_id = ?", (exercise_id,)).fetchone()
    new = next_schedule(_scheduler(cfg.review), row, grade, at)
    conn.execute(
        f"UPDATE study_cards SET {', '.join(f'{c} = ?' for c in _FSRS)}, reps = reps + 1,"
        " lapses = lapses + ? WHERE id = ?",
        (*(new[c] for c in _FSRS), new["lapse"], row["id"]),
    )


def record_attempt(
    conn: sqlite3.Connection,
    cfg: AppConfig,
    lesson: Lesson,
    exercise: Exercise,
    *,
    correct: bool,
    tries: int,
    hint: bool,
    source: Source,
    seconds: float | None,
    detail: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Ghi một lượt làm. Chỉ lượt đầu (``tries = 1``) tác động lịch ôn: sai thì vào lịch, ôn đúng thì giãn ra.
    Học xong cả bài thì các bài cốt lõi vào lịch để kiểm tra còn nhớ không."""
    at = now or datetime.now(UTC)
    eid = full_id(lesson, exercise)
    score = attempt_score(correct=correct, tries=tries, hint=hint)
    conn.execute("BEGIN")
    try:
        conn.execute(
            "INSERT INTO study_attempts (exercise_id, lesson_id, score, source, seconds, detail,"
            " attempted_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                eid,
                lesson.id,
                score,
                source,
                seconds,
                json.dumps(detail, ensure_ascii=False) if detail else None,
                iso(at),
            ),
        )
        conn.execute(
            "INSERT INTO study_lessons (lesson_id, started_at) VALUES (?, ?) ON CONFLICT (lesson_id)"
            " DO UPDATE SET started_at = COALESCE(started_at, excluded.started_at)",
            (lesson.id, iso(at)),
        )
        if tries <= 1 and (source == "review" or not correct):
            grade = Rating.Again if not correct else Rating.Hard if hint else Rating.Good
            _review_card(conn, cfg, eid, grade, at)
        done = {
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT exercise_id FROM study_attempts WHERE lesson_id = ?", (lesson.id,)
            )
        }
        if all(full_id(lesson, e) in done for e in lesson.exercises):
            conn.execute(
                "UPDATE study_lessons SET completed_at = COALESCE(completed_at, ?) WHERE lesson_id = ?",
                (iso(at), lesson.id),
            )
            carded = {r[0] for r in conn.execute("SELECT exercise_id FROM study_cards")}
            for e in lesson.exercises:
                if e.key and full_id(lesson, e) not in carded:
                    _review_card(conn, cfg, full_id(lesson, e), Rating.Good, at)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    latest = {a.exercise_id: a for a in _attempts(conn)}
    progress = lesson_progress(lesson, latest, _completed(conn).get(lesson.id), cfg.study)
    return {"score": score, "progress": progress.to_json()}


def dismiss(conn: sqlite3.Connection, cfg: AppConfig, lesson_id: str, now: datetime | None = None) -> str:
    until = iso((now or datetime.now(UTC)) + timedelta(days=cfg.study.dismiss_days))
    conn.execute(
        "INSERT INTO study_lessons (lesson_id, dismissed_until) VALUES (?, ?)"
        " ON CONFLICT (lesson_id) DO UPDATE SET dismissed_until = excluded.dismissed_until",
        (lesson_id, until),
    )
    return until


# --- luyện nhanh (trắc nghiệm tổng hợp, tìm tọa độ) --------------------------------------------------------


def record_drill(
    conn: sqlite3.Connection, *, kind: str, variant: str, correct: int, total: int, seconds: float
) -> dict[str, Any]:
    """Ghi một lượt; ``record`` cho biết lượt này vượt kỷ lục cũ của cùng kiểu chơi."""
    best = conn.execute(
        "SELECT MAX(correct) FROM study_drills WHERE kind = ? AND variant = ?", (kind, variant)
    ).fetchone()[0]
    with conn:
        conn.execute(
            "INSERT INTO study_drills (kind, variant, correct, total, seconds, played_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (kind, variant, correct, total, seconds, iso(datetime.now(UTC))),
        )
    return {"best": max(correct, best or 0), "record": best is not None and correct > best}


def drill_stats(conn: sqlite3.Connection, cfg: AppConfig) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT kind, variant, COUNT(*) AS plays, MAX(correct) AS best, SUM(correct) AS correct,"
        " SUM(total) AS total FROM study_drills GROUP BY kind, variant ORDER BY kind, variant"
    ).fetchall()
    return {
        "quiz_count": cfg.study.quiz_count,
        "coords_seconds": cfg.study.coords_seconds,
        "stats": [dict(r) for r in rows],
    }
