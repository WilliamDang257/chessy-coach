"""Nạp kho puzzle lớn (~5,7 triệu bài, ~25 triệu dòng chủ đề) chạy tiếp được sau khi tắt app.

Chèn thẳng vào ``puzzle_theme`` (khóa ``theme, rating, ...``) theo thứ tự file là chèn ngẫu nhiên vào một
B-tree lớn hơn bộ nhớ đệm: càng về sau càng chậm. Thay vào đó:

1. ``stage``: đọc file, ghi nối đuôi vào ``stage.db`` (file làm việc riêng, không thuộc schema của app). Mỗi
   lô ghi kèm số dòng đã xong trong cùng transaction nên điểm dừng luôn chính xác.
2. ``sort``: chép sang bảng đã sắp đúng thứ tự khóa của bảng đích (rowid = thứ tự khóa).
3. ``merge``: chèn vào kho ``puzzles.sqlite`` theo khúc ``merge_chunk`` dòng (mỗi khúc một transaction; DB
   chính là file khác nên không bị khóa); chèn đúng thứ tự khóa nên chỉ ghi tuần tự. Lệnh chèn là
   ``OR REPLACE``/``OR IGNORE`` nên làm lại một khúc (tắt app giữa chừng) không sai dữ liệu.

Nạp lại khi kho đã đầy đủ (``replace``): xóa toàn bộ ``puzzle_theme`` trước bước gộp chủ đề, vì khóa của
bảng này chứa rating/popularity/nb_plays có thể đã đổi.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from backend.puzzles.store import PuzzleRow

STAGE_FILE = "stage.db"

_STAGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS p (id TEXT, fen TEXT, moves TEXT, rating INTEGER, rating_dev INTEGER,
  popularity INTEGER, nb_plays INTEGER, themes TEXT, opening_tags TEXT);
CREATE TABLE IF NOT EXISTS t (theme TEXT, rating INTEGER, popularity INTEGER, nb_plays INTEGER,
  puzzle_id TEXT);
"""

Cancelled = Callable[[], bool]


class Stage:
    """File ``stage.db`` và trạng thái của một lần nạp (bảng ``meta``)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA synchronous = NORMAL")
        self.conn.execute("PRAGMA cache_size = -100000")
        self.conn.executescript(_STAGE_SCHEMA)

    def get(self, key: str, default: Any = None) -> Any:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return default if row is None else json.loads(row[0])

    def set(self, key: str, value: Any) -> None:
        self.conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )

    def close(self) -> None:
        self.conn.close()


def _guard(conn: sqlite3.Connection, cancelled: Cancelled | None) -> None:
    """Lệnh SQL dài (sắp xếp hàng chục triệu dòng) dừng được khi người dùng hủy hoặc app tắt."""
    if cancelled is not None:
        conn.set_progress_handler(lambda: 1 if cancelled() else 0, 100_000)


def stage_rows(
    stage: Stage,
    rows: Iterable[PuzzleRow],
    *,
    batch_size: int,
    on_batch: Callable[[int], None] | None = None,
    cancelled: Cancelled | None = None,
) -> int:
    """Bước 1: ghi các dòng chưa có trong ``stage.db`` (bỏ qua ``rows_done`` dòng đầu); trả tổng số dòng."""
    done = int(stage.get("rows_done", 0))
    skip = done
    batch: list[PuzzleRow] = []

    def flush() -> None:
        nonlocal done
        c = stage.conn
        c.execute("BEGIN")
        try:
            c.executemany(
                "INSERT INTO p VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                    for r in batch
                ],
            )
            c.executemany(
                "INSERT INTO t VALUES (?, ?, ?, ?, ?)",
                [
                    (theme, r.rating, r.popularity or 0, r.nb_plays or 0, r.id)
                    for r in batch
                    for theme in dict.fromkeys(r.themes.split())
                ],
            )
            done += len(batch)
            stage.set("rows_done", done)
            c.execute("COMMIT")
        except BaseException:
            c.execute("ROLLBACK")
            raise
        batch.clear()
        if on_batch is not None:
            on_batch(done)

    for row in rows:
        if skip:
            skip -= 1
            continue
        batch.append(row)
        if len(batch) >= batch_size:
            flush()
            if cancelled is not None and cancelled():
                raise InterruptedError("Đã dừng nạp puzzle")
    if batch:
        flush()
    return done


def sort_stage(stage: Stage, cancelled: Cancelled | None = None) -> None:
    """Bước 2: bảng ``ps``/``ts`` theo đúng thứ tự khóa của ``puzzles``/``puzzle_theme`` (rowid 1..n)."""
    c = stage.conn
    _guard(c, cancelled)
    try:
        if not stage.get("sorted_p", False):
            c.execute("DROP TABLE IF EXISTS ps")
            c.execute("CREATE TABLE ps AS SELECT * FROM p ORDER BY id")
            stage.set("sorted_p", True)
        if not stage.get("sorted_t", False):
            c.execute("DROP TABLE IF EXISTS ts")
            c.execute(
                "CREATE TABLE ts AS SELECT * FROM t ORDER BY theme, rating, popularity, nb_plays, puzzle_id"
            )
            stage.set("sorted_t", True)
        c.execute("DROP TABLE IF EXISTS p")  # bản chưa sắp không cần nữa; file làm việc bớt ~1 GB
        c.execute("DROP TABLE IF EXISTS t")
    except sqlite3.OperationalError as exc:
        if cancelled is not None and cancelled():
            raise InterruptedError("Đã dừng nạp puzzle") from exc
        raise
    finally:
        c.set_progress_handler(None, 0)


def merge_stage(
    store: sqlite3.Connection,
    stage: Stage,
    *,
    chunk: int,
    replace: bool,
    on_progress: Callable[[int, int], None] | None = None,
    cancelled: Cancelled | None = None,
) -> None:
    """Bước 3: gộp ``ps``/``ts`` vào kho theo khúc, ghi lại khúc đã xong trong ``stage.db``."""
    store.execute("ATTACH DATABASE ? AS stage", (str(stage.path),))
    try:
        n_p = int(store.execute("SELECT COALESCE(MAX(rowid), 0) FROM stage.ps").fetchone()[0])
        n_t = int(store.execute("SELECT COALESCE(MAX(rowid), 0) FROM stage.ts").fetchone()[0])
        total = n_p + n_t
        if replace and not stage.get("themes_cleared", False):
            store.execute("DELETE FROM puzzle_theme")
            stage.set("themes_cleared", True)
        steps = (
            (
                "merged_p",
                n_p,
                "INSERT OR REPLACE INTO puzzles (id, fen, moves, rating, rating_dev, popularity, nb_plays,"
                " themes, opening_tags) SELECT id, fen, moves, rating, rating_dev, popularity, nb_plays,"
                " themes, opening_tags FROM stage.ps WHERE rowid > ? AND rowid <= ?",
                0,
            ),
            (
                "merged_t",
                n_t,
                "INSERT OR IGNORE INTO puzzle_theme (theme, rating, popularity, nb_plays, puzzle_id)"
                " SELECT theme, rating, popularity, nb_plays, puzzle_id FROM stage.ts"
                " WHERE rowid > ? AND rowid <= ?",
                n_p,
            ),
        )
        for key, n, sql, offset in steps:
            pos = int(stage.get(key, 0))
            while pos < n:
                end = min(pos + chunk, n)
                store.execute("BEGIN IMMEDIATE")
                try:
                    store.execute(sql, (pos, end))
                    store.execute("COMMIT")
                except BaseException:
                    store.execute("ROLLBACK")
                    raise
                pos = end
                stage.set(key, pos)
                if on_progress is not None:
                    on_progress(offset + pos, total)
                if cancelled is not None and cancelled():
                    raise InterruptedError("Đã dừng nạp puzzle")
    finally:
        store.execute("DETACH DATABASE stage")
