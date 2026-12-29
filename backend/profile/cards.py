"""Thẻ ôn FSRS (M9): thế cờ người dùng từng sai, nước Claude chọn khi kết thúc phiên, puzzle giải sai.

- Thẻ ``mistake`` gắn với (game_id, ply), nên còn nguyên khi phân tích lại ván (``mistakes`` bị ghi lại):
  ``sync_mistake_cards`` nối lại ``mistake_id`` và cập nhật đáp án theo phân tích mới.
- Đáp án là nước tốt nhất Stockfish đã lưu (``move_analysis.best_uci``); thẻ puzzle lưu cả lời giải (gồm nước
  đáp của đối phương).
- Thẻ chưa ôn lần nào là "thẻ mới": mỗi ngày chỉ đưa ra ``review.new_per_day`` thẻ, thẻ được chọn tay,
  khai cuộc và puzzle trước, rồi blunder mất nhiều win % nhất. Thẻ đã ôn luôn được đưa ra khi đến hạn.
- Lịch ôn theo FSRS (thư viện ``fsrs``); sai = Again, đúng = Good trừ khi người dùng chọn mức khác.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, time, timedelta
from typing import Any, Literal

import chess
from fsrs import Card, Rating, Scheduler, State

from backend.core.config import ReviewConfig
from backend.core.errors import AppError
from backend.db.database import utcnow

Kind = Literal["mistake", "opening", "puzzle"]
RATINGS = {"again": Rating.Again, "hard": Rating.Hard, "good": Rating.Good, "easy": Rating.Easy}


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _dt(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value.replace("Z", "+00:00"))


def scheduler(cfg: ReviewConfig) -> Scheduler:
    return Scheduler(desired_retention=cfg.desired_retention, enable_fuzzing=cfg.enable_fuzzing)


def next_schedule(sched: Scheduler, row: sqlite3.Row, grade: Rating, at: datetime) -> dict[str, Any]:
    """Các cột lịch FSRS sau một lượt ôn; ``row`` có đủ cột FSRS (``review_cards`` hoặc ``study_cards``)."""
    card = Card(
        card_id=row["id"],
        state=State(row["state"]),
        step=row["step"],
        stability=row["stability"],
        difficulty=row["difficulty"],
        due=_dt(row["due"]),
        last_review=_dt(row["last_review"]),
    )
    new, _log = sched.review_card(card, grade, review_datetime=at)
    return {
        "due": _iso(new.due),
        "state": int(new.state),
        "step": new.step,
        "stability": new.stability,
        "difficulty": new.difficulty,
        "last_review": _iso(at),
        "lapse": int(grade == Rating.Again and row["state"] == int(State.Review)),
    }


def _fen(epd: str) -> str:
    return epd if len(epd.split()) >= 6 else f"{epd} 0 1"


def sync_mistake_cards(conn: sqlite3.Connection, cfg: ReviewConfig, *, game_id: int | None = None) -> int:
    """Tạo thẻ cho sai lầm của người dùng (loại trong ``review.mistake_kinds``) chưa có thẻ; thẻ đã có thì
    nối lại ``mistake_id`` và cập nhật thế cờ, đáp án. Trả về số thẻ mới."""
    kinds = list(cfg.mistake_kinds)
    if not kinds:
        return 0
    marks = ",".join("?" * len(kinds))
    sql = (
        "SELECT m.id, m.game_id, m.ply, ma.epd_before, ma.best_uci FROM mistakes m"
        " JOIN move_analysis ma ON ma.game_id = m.game_id AND ma.ply = m.ply"
        f" WHERE ma.is_user_move = 1 AND m.kind IN ({marks})"
    )
    args: list[Any] = list(kinds)
    if game_id is not None:
        sql += " AND m.game_id = ?"
        args.append(game_id)
    before = int(conn.execute("SELECT COUNT(*) FROM review_cards").fetchone()[0])
    now = utcnow()
    for r in conn.execute(sql, args).fetchall():
        conn.execute(
            "INSERT INTO review_cards (fen, answer_moves, kind, source, mistake_id, game_id, ply, due,"
            " created_at)"
            " VALUES (?, ?, 'mistake', 'app', ?, ?, ?, ?, ?)"
            " ON CONFLICT(game_id, ply) WHERE game_id IS NOT NULL DO UPDATE SET mistake_id ="
            " excluded.mistake_id,"
            " fen = excluded.fen, answer_moves = excluded.answer_moves",
            (_fen(r["epd_before"]), json.dumps([r["best_uci"]]), r["id"], r["game_id"], r["ply"], now, now),
        )
    return int(conn.execute("SELECT COUNT(*) FROM review_cards").fetchone()[0]) - before


def card_for_ply(conn: sqlite3.Connection, game_id: int, ply: int, source: str) -> int | None:
    """Thẻ cho một nước của người dùng trong ván đã phân tích (nút trong app, ``save_session_note``).

    Trả về id thẻ (thẻ đã có thì giữ lịch ôn); None nếu nước chưa phân tích hoặc là nước của đối thủ."""
    r = conn.execute(
        "SELECT ma.epd_before, ma.best_uci, m.id AS mistake_id, ma.is_user_move FROM move_analysis ma"
        " LEFT JOIN mistakes m ON m.game_id = ma.game_id AND m.ply = ma.ply WHERE ma.game_id = ? AND"
        " ma.ply = ?",
        (game_id, ply),
    ).fetchone()
    if r is None or not r["is_user_move"]:
        return None
    now = utcnow()
    conn.execute(
        "INSERT INTO review_cards (fen, answer_moves, kind, source, mistake_id, game_id, ply, due,"
        " created_at)"
        " VALUES (?, ?, 'mistake', ?, ?, ?, ?, ?, ?) ON CONFLICT(game_id, ply) WHERE game_id IS NOT NULL"
        " DO UPDATE SET suspended = 0,"
        " source = CASE WHEN excluded.source = 'app' THEN source ELSE excluded.source END",
        (_fen(r["epd_before"]), json.dumps([r["best_uci"]]), source, r["mistake_id"], game_id, ply, now, now),
    )
    row = conn.execute("SELECT id FROM review_cards WHERE game_id = ? AND ply = ?", (game_id, ply)).fetchone()
    return int(row["id"])


def puzzle_card(conn: sqlite3.Connection, puzzle_id: str) -> int | None:
    """Puzzle giải sai vào lịch ôn (thay vì gặp lại ngẫu nhiên). Thẻ bắt đầu sau nước đầu của đối phương."""
    p = conn.execute("SELECT fen, moves FROM puzzles WHERE id = ?", (puzzle_id,)).fetchone()
    if p is None:
        return None
    moves = p["moves"].split()
    board = chess.Board(p["fen"])
    board.push_uci(moves[0])
    now = utcnow()
    conn.execute(
        "INSERT INTO review_cards (fen, answer_moves, kind, source, puzzle_id, due, created_at)"
        " VALUES (?, ?, 'puzzle', 'app', ?, ?, ?) ON CONFLICT(puzzle_id) WHERE puzzle_id IS NOT NULL DO"
        " NOTHING",
        (board.fen(), json.dumps(moves[1:]), puzzle_id, now, now),
    )
    row = conn.execute("SELECT id FROM review_cards WHERE puzzle_id = ?", (puzzle_id,)).fetchone()
    return int(row["id"])


def _card_json(conn: sqlite3.Connection, r: sqlite3.Row) -> dict[str, Any]:
    card: dict[str, Any] = {
        "id": r["id"],
        "kind": r["kind"],
        "source": r["source"],
        "fen": r["fen"],
        "answer": json.loads(r["answer_moves"]),
        "to_move": "white" if chess.Board(r["fen"]).turn == chess.WHITE else "black",
        "due": r["due"],
        "reps": r["reps"],
        "lapses": r["lapses"],
    }
    board = chess.Board(r["fen"])
    card["answer_san"] = []
    for uci in card["answer"]:
        move = chess.Move.from_uci(uci)
        card["answer_san"].append(board.san(move))
        board.push(move)
    if r["game_id"] is not None:
        g = conn.execute(
            "SELECT ma.move_uci, ma.class, m.kind, m.motif, m.mindset, g.white_name, g.black_name,"
            " g.played_at"
            " FROM move_analysis ma JOIN games g ON g.id = ma.game_id"
            " LEFT JOIN mistakes m ON m.game_id = ma.game_id AND m.ply = ma.ply WHERE ma.game_id = ? AND"
            " ma.ply = ?",
            (r["game_id"], r["ply"]),
        ).fetchone()
        if g is not None:
            played = chess.Move.from_uci(g["move_uci"])
            card["game"] = {
                "game_id": r["game_id"],
                "ply": r["ply"],
                "played_san": chess.Board(r["fen"]).san(played),
                "mistake_kind": g["kind"],
                "motif": g["motif"],
                "mindset": g["mindset"],
                "white": g["white_name"],
                "black": g["black_name"],
                "played_at": g["played_at"],
            }
    if r["puzzle_id"] is not None:
        p = conn.execute("SELECT rating, themes FROM puzzles WHERE id = ?", (r["puzzle_id"],)).fetchone()
        if p is not None:
            card["puzzle"] = {"id": r["puzzle_id"], "rating": p["rating"], "themes": p["themes"].split()}
    return card


# Thứ tự thẻ mới. Nhóm 0: khai cuộc, puzzle, thẻ người dùng hoặc Claude chọn.
_NEW_ORDER = """
SELECT c.* FROM review_cards c
LEFT JOIN mistakes m ON m.id = c.mistake_id
LEFT JOIN move_analysis a ON a.game_id = c.game_id AND a.ply = c.ply
WHERE c.suspended = 0 AND c.reps = 0 AND c.due <= ? {kind}
ORDER BY CASE WHEN c.kind != 'mistake' OR c.source != 'app' OR m.id IS NULL THEN 0
              WHEN m.kind = 'blunder' THEN 1 WHEN m.kind = 'missed_tactic' THEN 2 ELSE 3 END,
         COALESCE(a.wp_drop, 0) DESC, c.due, c.id
LIMIT ?
"""


def _local_midnight(at: datetime) -> datetime:
    local = at.astimezone()
    return datetime.combine(local.date(), time()).astimezone()


def introduced_today(conn: sqlite3.Connection, at: datetime) -> int:
    """Số thẻ được ôn lần đầu trong ngày (theo giờ máy)."""
    row = conn.execute(
        "SELECT COUNT(*) FROM (SELECT 1 FROM card_reviews GROUP BY card_id HAVING MIN(reviewed_at) >= ?)",
        (_iso(_local_midnight(at)),),
    ).fetchone()
    return int(row[0])


def due_cards(
    conn: sqlite3.Connection,
    cfg: ReviewConfig,
    *,
    limit: int,
    now: datetime | None = None,
    kind: Kind | None = None,
) -> dict[str, Any]:
    """Thẻ cần ôn bây giờ: thẻ đã ôn đến hạn trước, rồi thẻ mới trong phần còn lại của hạn mức hôm nay."""
    moment = now or datetime.now(UTC)
    at = _iso(moment)
    only = "" if kind is None else " AND kind = ?"
    args: list[Any] = [at] if kind is None else [at, kind]
    base = "FROM review_cards WHERE suspended = 0 AND due <= ?" + only
    reviews = int(conn.execute(f"SELECT COUNT(*) {base} AND reps > 0", args).fetchone()[0])
    waiting = int(conn.execute(f"SELECT COUNT(*) {base} AND reps = 0", args).fetchone()[0])
    new = min(waiting, max(cfg.new_per_day - introduced_today(conn, moment), 0))
    rows = conn.execute(f"SELECT * {base} AND reps > 0 ORDER BY due, id LIMIT ?", [*args, limit]).fetchall()
    room = min(new, limit - len(rows))
    if room > 0:
        rows += conn.execute(_NEW_ORDER.format(kind=only.replace("kind", "c.kind")), [*args, room]).fetchall()
    total = int(conn.execute("SELECT COUNT(*) FROM review_cards WHERE suspended = 0").fetchone()[0])
    upcoming = conn.execute(
        "SELECT MIN(due) FROM review_cards WHERE suspended = 0 AND due > ?", (at,)
    ).fetchone()[0]
    if waiting > new and cfg.new_per_day > 0:  # còn thẻ mới xếp hàng: sang ngày mai có lượt tiếp
        tomorrow = _iso(_local_midnight(_local_midnight(moment) + timedelta(hours=36)))
        upcoming = min(upcoming, tomorrow) if upcoming else tomorrow
    return {
        "due_count": reviews + new,
        "new_waiting": waiting - new,
        "total": total,
        "next_due": upcoming,
        "cards": [_card_json(conn, r) for r in rows],
    }


def week_load(conn: sqlite3.Connection, cfg: ReviewConfig, week_end: str) -> int:
    """Ước tính số thẻ ôn trong một tuần: thẻ đã ôn đến hạn trước ``week_end``, thẻ mới theo hạn mức."""
    row = conn.execute(
        "SELECT COALESCE(SUM(reps > 0), 0), COALESCE(SUM(reps = 0), 0) FROM review_cards"
        " WHERE suspended = 0 AND due < ?",
        (week_end,),
    ).fetchone()
    return int(row[0]) + min(int(row[1]), 7 * cfg.new_per_day)


def answer_card(
    conn: sqlite3.Connection,
    cfg: ReviewConfig,
    card_id: int,
    *,
    correct: bool,
    seconds: float | None = None,
    rating: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Ghi một lượt ôn và tính lịch mới. Sai luôn là Again; đúng mặc định Good, có thể chọn Hard/Easy."""
    r = conn.execute("SELECT * FROM review_cards WHERE id = ?", (card_id,)).fetchone()
    if r is None:
        raise AppError("card_not_found", f"Không có thẻ ôn #{card_id}", status=404)
    if not correct:
        grade = Rating.Again
    elif rating is None:
        grade = Rating.Good
    elif rating in RATINGS and rating != "again":
        grade = RATINGS[rating]
    else:
        raise AppError("invalid_params", "rating phải là hard, good hoặc easy khi trả lời đúng")
    at = now or datetime.now(UTC)
    new = next_schedule(scheduler(cfg), r, grade, at)
    conn.execute("BEGIN")
    try:
        conn.execute(
            "UPDATE review_cards SET due = ?, state = ?, step = ?, stability = ?, difficulty = ?,"
            " last_review = ?,"
            " reps = reps + 1, lapses = lapses + ? WHERE id = ?",
            (
                new["due"],
                new["state"],
                new["step"],
                new["stability"],
                new["difficulty"],
                new["last_review"],
                new["lapse"],
                card_id,
            ),
        )
        conn.execute(
            "INSERT INTO card_reviews (card_id, reviewed_at, rating, correct, seconds) VALUES (?, ?, ?, ?,"
            " ?)",
            (card_id, _iso(at), int(grade), int(correct), seconds),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {
        "card_id": card_id,
        "rating": grade.name.lower(),
        "due": new["due"],
        "state": State(new["state"]).name.lower(),
    }


def suspend_card(conn: sqlite3.Connection, card_id: int) -> None:
    cur = conn.execute("UPDATE review_cards SET suspended = 1 WHERE id = ?", (card_id,))
    if cur.rowcount == 0:
        raise AppError("card_not_found", f"Không có thẻ ôn #{card_id}", status=404)
