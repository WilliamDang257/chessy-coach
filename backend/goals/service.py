"""Mục tiêu: tạo, đọc, gap analysis. Dùng chung cho REST (`/api/goals`) và công cụ MCP (set_goal, ...)."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

from backend.core.config import AppConfig
from backend.core.errors import AppError
from backend.db.database import utcnow
from backend.goals.gap import (
    BENCHMARKS_PATH,
    Benchmarks,
    band_for,
    gap_analysis,
    live_benchmarks_path,
    to_lichess,
)
from backend.goals.skills import take_snapshot

GoalPlatform = Literal["chesscom", "lichess"]
GoalTimeClass = Literal["blitz", "rapid", "classical"]


def current_elo(conn: sqlite3.Connection, platform: str, time_class: str) -> int | None:
    row = conn.execute(
        "SELECT rating FROM rating_history WHERE platform = ? AND time_class = ? ORDER BY date DESC LIMIT 1",
        (platform, time_class),
    ).fetchone()
    return int(row["rating"]) if row else None


def goal_view(conn: sqlite3.Connection, cfg: AppConfig, row: sqlite3.Row) -> dict[str, Any]:
    target_lichess = to_lichess(row["target_elo"], row["platform"], row["time_class"], cfg)
    return {
        "goal_id": row["id"],
        "target_elo": row["target_elo"],
        "platform": row["platform"],
        "time_class": row["time_class"],
        "deadline": row["deadline"],
        "minutes_per_week": row["minutes_per_week"],
        "baseline_at": row["baseline_at"],
        "status": row["status"],
        "created_at": row["created_at"],
        "current_elo": current_elo(conn, row["platform"], row["time_class"]),
        "target_lichess_elo": target_lichess,
        "target_band": band_for(target_lichess, cfg, row["time_class"]),
    }


def _window_of(path: Path) -> str | None:
    try:
        db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            row = db.execute("SELECT value FROM meta WHERE key = 'window_games'").fetchone()
        finally:
            db.close()
    except sqlite3.Error:
        return None
    return str(row[0]) if row else None


def benchmarks_path(cfg: AppConfig) -> Path:
    """Bảng xuất vào thư mục dữ liệu (mới nhất) nếu có, không thì bảng đóng gói. Bảng xuất còn sót từ bản app
    có cửa sổ chỉ số khác thì bỏ qua: khoảng P25–P75 của nó không cùng thang với chỉ số hiện tại."""
    live = live_benchmarks_path()
    if live is not None and _window_of(live) in (None, str(cfg.metrics.window_games)):
        return live
    return BENCHMARKS_PATH


def benchmarks(cfg: AppConfig, engine_version: str | None) -> Benchmarks:
    return Benchmarks(
        benchmarks_path(cfg), engine_version=engine_version or None, depth=cfg.engine.metric_depth
    )


def goal_row(conn: sqlite3.Connection, goal_id: int) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone()
    if row is None:
        raise AppError("goal_not_found", f"Không có mục tiêu #{goal_id}", status=404)
    return row


def active_goals(conn: sqlite3.Connection, cfg: AppConfig) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM goals WHERE status = 'active' ORDER BY id DESC").fetchall()
    return [goal_view(conn, cfg, r) for r in rows]


def create_goal(
    conn: sqlite3.Connection,
    cfg: AppConfig,
    *,
    target_elo: int,
    platform: GoalPlatform,
    time_class: GoalTimeClass,
    deadline: date,
    minutes_per_week: int,
    created_via: Literal["app", "claude", "chat"],
) -> dict[str, Any]:
    if deadline <= datetime.now(UTC).date():
        raise AppError(
            "invalid_deadline", "Thời hạn phải ở tương lai", details={"deadline": deadline.isoformat()}
        )
    # Ảnh chụp chỉ số ban đầu (không có ván nào thì mốc là lúc đặt mục tiêu).
    baseline = take_snapshot(conn, cfg, platform=platform, time_class=time_class) or utcnow()
    cur = conn.execute(
        "INSERT INTO goals (target_elo, platform, time_class, deadline, minutes_per_week, baseline_at,"
        " created_via, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (target_elo, platform, time_class, deadline.isoformat(), minutes_per_week, baseline, created_via,
         utcnow()),
    )  # fmt: skip
    return goal_view(conn, cfg, goal_row(conn, int(cur.lastrowid or 0)))


def goal_gap(
    conn: sqlite3.Connection, cfg: AppConfig, goal_id: int, *, engine_version: str | None
) -> dict[str, Any]:
    row = goal_row(conn, goal_id)
    result = gap_analysis(
        conn,
        cfg,
        benchmarks(cfg, engine_version),
        platform=row["platform"],
        time_class=row["time_class"],
        target_elo=row["target_elo"],
    )
    return {"goal_id": goal_id, **result}
