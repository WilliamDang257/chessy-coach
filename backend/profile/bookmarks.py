"""Đánh dấu ván để xem lại hoặc phân tích sâu sau (bảng ``game_bookmarks``).

Ghi chú là nội dung của người dùng: không ghi vào log. Giới hạn độ dài dùng ``notes.max_text_chars``.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from backend.core.config import AppConfig
from backend.core.errors import AppError
from backend.db.database import utcnow


def get_bookmark(conn: sqlite3.Connection, game_id: int) -> dict[str, Any] | None:
    r = conn.execute(
        "SELECT note, created_at, updated_at FROM game_bookmarks WHERE game_id = ?", (game_id,)
    ).fetchone()
    return dict(r) if r else None


def save_bookmark(
    conn: sqlite3.Connection, cfg: AppConfig, game_id: int, *, note: str | None
) -> dict[str, Any]:
    """Đánh dấu ván (hoặc sửa ghi chú nếu đã đánh dấu); trả dấu sau khi lưu."""
    if conn.execute("SELECT 1 FROM games WHERE id = ?", (game_id,)).fetchone() is None:
        raise AppError("game_not_found", f"Không có ván #{game_id}", status=404)
    text = (note or "").strip()
    if len(text) > cfg.notes.max_text_chars:
        raise AppError("invalid_params", f"Ghi chú dài quá {cfg.notes.max_text_chars} ký tự", status=422)
    now = utcnow()
    conn.execute(
        "INSERT INTO game_bookmarks (game_id, note, created_at, updated_at) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (game_id) DO UPDATE SET note = excluded.note, updated_at = excluded.updated_at",
        (game_id, text, now, now),
    )
    bookmark = get_bookmark(conn, game_id)
    assert bookmark is not None
    return bookmark


def delete_bookmark(conn: sqlite3.Connection, game_id: int) -> bool:
    return conn.execute("DELETE FROM game_bookmarks WHERE game_id = ?", (game_id,)).rowcount > 0
