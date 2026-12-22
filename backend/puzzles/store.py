"""Kho puzzle: nạp file CSV của Lichess, chọn bài theo bộ lọc, ghi lượt giải và cập nhật Elo puzzle.

Cột file Lichess: PuzzleId, FEN, Moves, Rating, RatingDeviation, Popularity, NbPlays, Themes, GameUrl,
OpeningTags. ``FEN`` là thế cờ trước nước đầu của đối phương; người giải đi từ nước thứ hai của ``Moves``.
"""

from __future__ import annotations

import csv
import json
import sqlite3
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import chess

from backend.core.config import PuzzlesConfig
from backend.core.errors import AppError
from backend.db.database import utcnow
from backend.puzzles.glicko2 import Rating, update
from backend.puzzles.themes import OVERALL, group_of, groups_of

STATE_KEY = "puzzle_store"  # settings: {"count", "imported_at", "source"}
_HEADER = "PuzzleId"


@dataclass(frozen=True)
class PuzzleRow:
    id: str
    fen: str
    moves: str
    rating: int
    rating_dev: int | None
    popularity: int | None
    nb_plays: int | None
    themes: str
    opening_tags: str | None


def _int(value: str) -> int | None:
    return int(value) if value.strip() else None


def parse_rows(lines: Iterable[str]) -> Iterator[PuzzleRow]:
    """Dòng CSV → PuzzleRow; bỏ dòng tiêu đề và dòng hỏng (thiếu cột)."""
    for row in csv.reader(lines):
        if len(row) < 8 or row[0] == _HEADER:
            continue
        rating = _int(row[3])
        if rating is None:
            continue
        yield PuzzleRow(
            id=row[0],
            fen=row[1],
            moves=row[2],
            rating=rating,
            rating_dev=_int(row[4]),
            popularity=_int(row[5]),
            nb_plays=_int(row[6]),
            themes=row[7],
            opening_tags=(row[9] if len(row) > 9 else "") or None,
        )


def insert_batch(conn: sqlite3.Connection, rows: list[PuzzleRow], *, replace: bool = True) -> None:
    """Ghi một lô trong một transaction. ``replace``: kho đã có bài (nạp lại), xóa dòng chủ đề cũ trước vì
    khóa của ``puzzle_theme`` chứa rating/popularity/nb_plays; nạp lần đầu bỏ bước này cho nhanh."""
    conn.execute("BEGIN")
    try:
        if replace:
            conn.executemany("DELETE FROM puzzle_theme WHERE puzzle_id = ?", [(r.id,) for r in rows])
        conn.executemany(
            "INSERT OR REPLACE INTO puzzles (id, fen, moves, rating, rating_dev, popularity, nb_plays,"
            " themes, opening_tags) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    r.id,
                    r.fen,
                    r.moves,
                    r.rating,
                    r.rating_dev,
                    r.popularity,
                    r.nb_plays,
                    r.themes,
                    r.opening_tags,
                )
                for r in rows
            ],
        )
        conn.executemany(
            "INSERT OR IGNORE INTO puzzle_theme (theme, rating, popularity, nb_plays, puzzle_id)"
            " VALUES (?, ?, ?, ?, ?)",
            [
                (t, r.rating, r.popularity or 0, r.nb_plays or 0, r.id)
                for r in rows
                for t in dict.fromkeys(r.themes.split())
            ],
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def import_rows(
    conn: sqlite3.Connection,
    rows: Iterable[PuzzleRow],
    *,
    batch_size: int,
    source: str,
    on_batch: Callable[[int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> int:
    """Nạp toàn bộ ``rows``; trả về số puzzle. Lưu trạng thái kho vào ``settings`` khi xong."""
    done = 0
    replace = bool(conn.execute("SELECT EXISTS (SELECT 1 FROM puzzles)").fetchone()[0])
    batch: list[PuzzleRow] = []
    for row in rows:
        batch.append(row)
        if len(batch) >= batch_size:
            insert_batch(conn, batch, replace=replace)
            done += len(batch)
            batch = []
            if on_batch is not None:
                on_batch(done)
            if cancelled is not None and cancelled():
                raise InterruptedError("Đã dừng nạp puzzle")
    if batch:
        insert_batch(conn, batch, replace=replace)
        done += len(batch)
        if on_batch is not None:
            on_batch(done)
    save_state(conn, source)
    return done


def save_state(conn: sqlite3.Connection, source: str) -> dict[str, Any]:
    """Ghi trạng thái kho (số bài, lúc nạp, nguồn) vào ``settings``: kho được coi là đã nạp xong."""
    total = int(conn.execute("SELECT COUNT(*) FROM puzzles").fetchone()[0])
    state = {"count": total, "imported_at": utcnow(), "source": source}
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (STATE_KEY, json.dumps(state)),
    )
    return state


def store_state(conn: sqlite3.Connection) -> dict[str, Any] | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (STATE_KEY,)).fetchone()
    if row is None:
        return None
    state: dict[str, Any] = json.loads(row["value"])
    return state


# --- Elo puzzle theo nhóm chủ đề ----------------------------------------------------------------------------


def _rating_row(conn: sqlite3.Connection, group: str) -> Rating | None:
    row = conn.execute(
        "SELECT rating, rd, volatility FROM theme_ratings WHERE theme_group = ?", (group,)
    ).fetchone()
    return None if row is None else Rating(row["rating"], row["rd"], row["volatility"])


def current_rating(conn: sqlite3.Connection, cfg: PuzzlesConfig, group: str) -> Rating:
    """Nhóm chưa có dữ liệu khởi đầu bằng rating ``overall`` (RD = initial_rd)."""
    found = _rating_row(conn, group)
    if found is not None:
        return found
    overall = _rating_row(conn, OVERALL)
    base = overall.rating if overall is not None else cfg.initial_rating
    return Rating(base, cfg.initial_rd, cfg.initial_volatility)


def ratings(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT theme_group, rating, rd, attempts, updated_at FROM theme_ratings"
        " ORDER BY theme_group = 'overall' DESC, attempts DESC"
    ).fetchall()
    return [
        {
            "group": r["theme_group"],
            "rating": round(r["rating"]),
            "rd": round(r["rd"]),
            "attempts": r["attempts"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]


def record_attempt(
    conn: sqlite3.Connection,
    cfg: PuzzlesConfig,
    puzzle_id: str,
    *,
    solved: bool,
    seconds: float | None,
    revealed: bool,
    source: str = "app",
) -> dict[str, Any]:
    """Ghi lượt giải; cập nhật ``overall`` và mọi nhóm của puzzle. Xem đáp án tính là thua."""
    p = conn.execute("SELECT rating, rating_dev, themes FROM puzzles WHERE id = ?", (puzzle_id,)).fetchone()
    if p is None:
        raise AppError("puzzle_not_found", f"Không có puzzle {puzzle_id}", status=404)
    win = solved and not revealed
    game = (float(p["rating"]), float(p["rating_dev"] or cfg.initial_rd), 1.0 if win else 0.0)
    now = utcnow()
    changes: list[dict[str, Any]] = []
    conn.execute("BEGIN")
    try:
        conn.execute(
            "INSERT INTO puzzle_attempts (puzzle_id, attempted_at, solved, seconds, revealed, source)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (puzzle_id, now, int(win), seconds, int(revealed), source),
        )
        # overall trước: nhóm mới khởi đầu bằng rating overall trước lượt này.
        before = {g: current_rating(conn, cfg, g) for g in groups_of(p["themes"].split())}
        for group, old in before.items():
            new = update(old, [game], cfg.tau)
            conn.execute(
                "INSERT INTO theme_ratings (theme_group, rating, rd, volatility, attempts, updated_at)"
                " VALUES (?, ?, ?, ?, 1, ?) ON CONFLICT(theme_group) DO UPDATE SET rating = excluded.rating,"
                " rd = excluded.rd, volatility = excluded.volatility, attempts = attempts + 1,"
                " updated_at = excluded.updated_at",
                (group, new.rating, new.rd, new.volatility, now),
            )
            changes.append({"group": group, "before": round(old.rating), "after": round(new.rating)})
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"puzzle_id": puzzle_id, "solved": win, "ratings": changes}


# --- chọn bài -----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PuzzleFilter:
    themes: tuple[str, ...] = ()
    exclude_themes: tuple[str, ...] = ()
    rating_min: int | None = None
    rating_max: int | None = None
    count: int | None = None


def rating_range(conn: sqlite3.Connection, cfg: PuzzlesConfig, f: PuzzleFilter) -> tuple[int, int, str]:
    """Khoảng Elo: theo tham số, nếu thiếu thì Elo của nhóm chủ đề đầu tiên (hoặc overall) ± rating_window."""
    group = next((g for t in f.themes if (g := group_of(t)) is not None), OVERALL)
    center = round(current_rating(conn, cfg, group).rating)
    lo = f.rating_min if f.rating_min is not None else center - cfg.rating_window
    hi = f.rating_max if f.rating_max is not None else center + cfg.rating_window
    if lo > hi:
        raise AppError("invalid_params", "rating_min phải nhỏ hơn rating_max")
    return lo, hi, group


def select_puzzles(
    conn: sqlite3.Connection,
    cfg: PuzzlesConfig,
    f: PuzzleFilter,
    *,
    rng: Callable[[list[sqlite3.Row], int], list[sqlite3.Row]] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Bài theo bộ lọc: mọi chủ đề trong ``themes`` (giao), không có chủ đề nào trong ``exclude_themes``,
    Elo trong khoảng, độ phổ biến và số lượt giải tối thiểu, bỏ bài đã giải đúng trong ``hide_solved_days``.
    Lấy ``count × candidate_factor`` bài phổ biến nhất rồi chọn ngẫu nhiên ``count`` bài."""
    import random

    count = f.count or cfg.default_count
    lo, hi, group = rating_range(conn, cfg, f)
    since = ((now or datetime.now(UTC)) - timedelta(days=cfg.hide_solved_days)).isoformat(timespec="seconds")
    since = since.replace("+00:00", "Z")
    # Lọc và xếp hạng chỉ trên chỉ mục (idx_puzzles_pick / khóa của puzzle_theme), đọc dòng đầy đủ sau LIMIT.
    solved = (
        "NOT EXISTS (SELECT 1 FROM puzzle_attempts a WHERE a.puzzle_id = {id} AND a.solved = 1"
        " AND a.attempted_at >= ?)"
    )
    args: list[Any]
    if f.themes:
        where = ["t.theme = ?", "t.rating BETWEEN ? AND ?", "t.popularity >= ?", "t.nb_plays >= ?"]
        args = [f.themes[0], lo, hi, cfg.min_popularity, cfg.min_plays]
        for theme in f.themes[1:]:
            where.append(
                "EXISTS (SELECT 1 FROM puzzle_theme t2 WHERE t2.theme = ? AND t2.rating = t.rating"
                " AND t2.popularity = t.popularity AND t2.nb_plays = t.nb_plays"
                " AND t2.puzzle_id = t.puzzle_id)"
            )
            args.append(theme)
        ref, table, order = "t.puzzle_id", "puzzle_theme t", "t.popularity"
    else:
        where = ["p.rating BETWEEN ? AND ?", "p.popularity >= ?", "p.nb_plays >= ?"]
        args = [lo, hi, cfg.min_popularity, cfg.min_plays]
        ref, table, order = "p.id", "puzzles p INDEXED BY idx_puzzles_pick", "p.popularity"
    for theme in f.exclude_themes:
        where.append(
            f"NOT EXISTS (SELECT 1 FROM puzzle_theme t3 WHERE t3.theme = ? AND t3.puzzle_id = {ref})"
        )
        args.append(theme)
    where.append(solved.format(id=ref))
    args.append(since)
    ids = f"SELECT {ref} AS id FROM {table} WHERE {' AND '.join(where)} ORDER BY {order} DESC LIMIT ?"
    args.append(count * cfg.candidate_factor)
    cols = "p.id, p.fen, p.moves, p.rating, p.popularity, p.nb_plays, p.themes, p.opening_tags"
    sql = f"SELECT {cols} FROM ({ids}) c JOIN puzzles p ON p.id = c.id"
    candidates = conn.execute(sql, args).fetchall()
    pick = rng or (lambda rows, k: random.sample(rows, min(k, len(rows))))
    chosen = pick(candidates, count)
    return {
        "rating_range": [lo, hi],
        "rating_group": group,
        "available": len(candidates),
        "puzzles": [puzzle_json(r) for r in chosen],
    }


def puzzle_json(row: sqlite3.Row) -> dict[str, Any]:
    """Puzzle cho UI và công cụ: thế cờ người giải phải đi (sau nước đầu của đối phương) và lời giải SAN."""
    board = chess.Board(row["fen"])
    moves = row["moves"].split()
    first = chess.Move.from_uci(moves[0])
    opponent_san = board.san(first)
    board.push(first)
    start_fen = board.fen()
    solution_san: list[str] = []
    for uci in moves[1:]:
        move = chess.Move.from_uci(uci)
        solution_san.append(board.san(move))
        board.push(move)
    return {
        "id": row["id"],
        "fen": row["fen"],
        "moves": moves,
        "start_fen": start_fen,
        "opponent_move": {"uci": moves[0], "san": opponent_san},
        "solution": moves[1:],
        "solution_san": solution_san,
        "to_move": "white" if chess.Board(start_fen).turn == chess.WHITE else "black",
        "rating": row["rating"],
        "popularity": row["popularity"],
        "nb_plays": row["nb_plays"],
        "themes": row["themes"].split(),
        "opening_tags": (row["opening_tags"] or "").split(),
    }
