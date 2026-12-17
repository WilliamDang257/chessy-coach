"""Router REST của M2 cho giai đoạn 1 (tiền tố ``/api``)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

import chess
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from backend import __version__
from backend.api.common import AppError, get_ctx, require_token
from backend.api.games_query import game_detail, game_explain, list_games
from backend.context import AppContext
from backend.db.database import schema_version, utcnow
from backend.engine.service import USER_PRIORITY
from backend.goals.gap import BENCHMARKS_PATH, Benchmarks, band_for, gap_analysis, to_lichess
from backend.goals.skills import take_snapshot
from backend.sync.service import import_pgn

router = APIRouter(prefix="/api", dependencies=[Depends(require_token)])
Ctx = Annotated[AppContext, Depends(get_ctx)]
Platform = Literal["chesscom", "lichess"]
MAX_PGN_CHARS = 20_000_000


# --- hệ thống -----------------------------------------------------------------------


@router.get("/health")
async def health(ctx: Ctx) -> dict[str, Any]:
    return {
        "status": "ok",
        "version": __version__,
        "schema_version": schema_version(ctx.conn),
        "openings": len(ctx.book),
        "engine": {
            "available": ctx.engine_error is None,
            "version": ctx.engine_bg.version or None,
            "error": ctx.engine_error,
        },
    }


@router.get("/tips/params")
async def tips_params(ctx: Ctx) -> dict[str, Any]:
    """Các ngưỡng đang dùng, để trang Mẹo & thuật ngữ giải thích bằng số thật (không ghi cứng ở UI)."""
    cfg = ctx.cfg
    c, m, a = cfg.classification, cfg.mindset, cfg.analysis
    return {
        "metric_depth": cfg.engine.metric_depth,
        "display_depth": cfg.engine.display_depth,
        "display_multipv": cfg.engine.display_multipv,
        "max_time_per_position_s": cfg.engine.max_time_per_position_s,
        "inaccuracy": c.inaccuracy,
        "mistake": c.mistake,
        "blunder": c.blunder,
        "missed_tactic": c.missed_tactic,
        "decided_win_best": c.decided_win_best,
        "decided_win_played": c.decided_win_played,
        "decided_loss_best": c.decided_loss_best,
        "opening_last_move": cfg.phases.opening_last_move,
        "endgame_material": cfg.phases.endgame_material,
        "min_moves_for_metrics": cfg.metrics.min_moves_for_metrics,
        "window_games": cfg.metrics.window_games,
        "low_time_pct": round(cfg.metrics.low_time_fraction * 100),
        "estimated_moves": cfg.time_class.estimated_moves,
        "bullet_max": cfg.time_class.bullet_max,
        "blitz_max": cfg.time_class.blitz_max,
        "rapid_max": cfg.time_class.rapid_max,
        "mobility_delta": cfg.explain.mobility_delta,
        "line_plies": cfg.explain.line_plies,
        "threat_wp": m.threat_wp,
        "only_move_gap": m.only_move_gap,
        "rushed_pct": round(m.rushed_ratio * 100),
        "let_go_wp": m.let_go_wp,
        "no_plan_streak": m.no_plan_streak,
        "auto_recent_games": a.auto_recent_games,
        "auto_min_base_min": a.auto_min_base_s / 60,
        "auto_max_age_days": a.auto_max_age_days,
    }


# --- ván cờ -------------------------------------------------------------------------


@router.get("/games")
async def games(
    ctx: Ctx,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    platform: Literal["chesscom", "lichess", "local"] | None = None,
) -> dict[str, Any]:
    result = list_games(ctx.conn, limit=limit, offset=offset, platform=platform)
    for g in result["items"]:
        g["analysis_progress"] = _progress(ctx, g)
    return result


def _progress(ctx: AppContext, g: dict[str, Any]) -> dict[str, Any] | None:
    """Tiến độ ván đang phân tích: {stage: positions|mistakes, done, total}; None khi không chạy."""
    return ctx.analysis.progress.get(g["id"]) if g["analysis_status"] == "running" else None


@router.get("/games/{game_id}")
async def game(ctx: Ctx, game_id: int) -> dict[str, Any]:
    detail = game_detail(ctx.conn, game_id)
    if detail is None:
        raise AppError("game_not_found", f"Không có ván #{game_id}", status=404)
    detail["analysis_progress"] = _progress(ctx, detail)
    return detail


@router.get("/games/{game_id}/explain")
async def explain(
    ctx: Ctx,
    game_id: int,
    ply: Annotated[int, Query(ge=1)],
    depth: Literal["short", "medium", "deep"] = "medium",
) -> dict[str, Any]:
    """Giải thích nước thứ ``ply`` theo tầng (explain_move). Sự kiện có cấu trúc; UI/Claude diễn đạt."""
    try:
        result = game_explain(
            ctx.conn, game_id, ply, depth=depth, mobility_delta=ctx.cfg.explain.mobility_delta
        )
    except ValueError as exc:
        raise AppError("invalid_ply", str(exc)) from exc
    if result is None:
        raise AppError("game_not_found", f"Không có ván #{game_id}", status=404)
    return result


@router.get("/games/{game_id}/mistakes")
async def game_mistakes(ctx: Ctx, game_id: int) -> list[dict[str, Any]]:
    detail = await game(ctx, game_id)
    mistakes: list[dict[str, Any]] = detail["mistakes"]
    return mistakes


class ImportBody(BaseModel):
    pgn: str = Field(min_length=1, max_length=MAX_PGN_CHARS)
    color: Literal["white", "black"] | None = None


@router.post("/games/import")
async def import_games(ctx: Ctx, body: ImportBody) -> dict[str, Any]:
    summary = await import_pgn(
        ctx.conn, ctx.bus, body.pgn, usernames=ctx.sync.usernames(), color=body.color, cfg=ctx.cfg
    )
    return {"added": summary.added, "duplicates": summary.duplicates, "errors": summary.errors}


@router.post("/games/{game_id}/analyze")
async def reanalyze(ctx: Ctx, game_id: int) -> dict[str, Any]:
    if ctx.conn.execute("SELECT 1 FROM games WHERE id = ?", (game_id,)).fetchone() is None:
        raise AppError("game_not_found", f"Không có ván #{game_id}", status=404)
    if ctx.engine_error:
        raise AppError("engine_unavailable", ctx.engine_error, status=503)
    job_id = ctx.analysis.enqueue(game_id, priority=USER_PRIORITY)
    return {"queued": job_id is not None}


# --- đồng bộ, Elo -------------------------------------------------------------------


@router.post("/sync")
async def sync_now(ctx: Ctx, platform: Platform | None = None) -> dict[str, Any]:
    configured = ctx.sync.configured_platforms()
    targets = [platform] if platform else configured
    missing = [p for p in targets if p not in configured]
    if missing:
        raise AppError(
            "sync_not_configured", "Chưa nhập username cho nền tảng này", details={"platforms": missing}
        )
    queued = [p for p in targets if ctx.sync.enqueue(p) is not None]
    return {"queued": queued, "already_running": [p for p in targets if p not in queued]}


@router.get("/sync/status")
async def sync_status(ctx: Ctx) -> dict[str, Any]:
    states = [
        dict(r)
        for r in ctx.conn.execute(
            "SELECT platform, username, last_end_time, last_success_at, last_error"
            " FROM sync_state ORDER BY platform"
        )
    ]
    jobs: dict[str, dict[str, int]] = {}
    for r in ctx.conn.execute(
        "SELECT kind, status, COUNT(*) AS n FROM jobs WHERE status != 'done' GROUP BY kind, status"
    ):
        jobs.setdefault(r["kind"], {})[r["status"]] = r["n"]
    analysis_jobs = jobs.get("analyze", {})
    pending = analysis_jobs.get("queued", 0) + analysis_jobs.get("running", 0)
    return {
        "platforms": states,
        "jobs": jobs,
        "games_pending_analysis": pending,
        "progress": ctx.sync.progress(),
    }


@router.get("/ratings")
async def ratings(
    ctx: Ctx, platform: Platform | None = None, time_class: str | None = None
) -> list[dict[str, Any]]:
    sql = "SELECT platform, time_class, date, rating FROM rating_history WHERE 1 = 1"
    params: list[Any] = []
    if platform:
        sql += " AND platform = ?"
        params.append(platform)
    if time_class:
        sql += " AND time_class = ?"
        params.append(time_class)
    return [dict(r) for r in ctx.conn.execute(sql + " ORDER BY date", params)]


# --- thế cờ đang xem ------------------------------------------------------------------


class CurrentView(BaseModel):
    kind: Literal["game", "puzzle", "analysis"]
    ref_id: str | None = None
    ply: int | None = Field(default=None, ge=0)
    fen: str


@router.get("/view/current")
async def get_view(ctx: Ctx) -> dict[str, Any] | None:
    row = ctx.conn.execute(
        "SELECT kind, ref_id, ply, fen, updated_at FROM current_view WHERE id = 1"
    ).fetchone()
    return dict(row) if row else None


@router.put("/view/current")
async def put_view(ctx: Ctx, body: CurrentView) -> dict[str, Any]:
    try:
        chess.Board(body.fen)
    except ValueError as exc:
        raise AppError("invalid_fen", f"FEN không hợp lệ: {exc}") from exc
    now = utcnow()
    ctx.conn.execute(
        "INSERT INTO current_view (id, kind, ref_id, ply, fen, updated_at) VALUES (1, ?, ?, ?, ?, ?)"
        " ON CONFLICT (id) DO UPDATE SET kind = excluded.kind, ref_id = excluded.ref_id, ply = excluded.ply,"
        " fen = excluded.fen, updated_at = excluded.updated_at",
        (body.kind, body.ref_id, body.ply, body.fen, now),
    )
    return {**body.model_dump(), "updated_at": now}


# --- cài đặt ------------------------------------------------------------------------


class SettingsBody(BaseModel):
    language: Literal["vi", "en"] | None = None
    chesscom_username: str | None = Field(default=None, max_length=50)
    lichess_username: str | None = Field(default=None, max_length=50)
    lichess_token: str | None = Field(default=None, max_length=200)  # "" = xóa


def _setting(ctx: AppContext, key: str, default: Any) -> Any:
    row = ctx.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def _set_setting(ctx: AppContext, key: str, value: Any) -> None:
    ctx.conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value)),
    )


def _settings_view(ctx: AppContext) -> dict[str, Any]:
    users = {
        r["platform"]: r["username"] for r in ctx.conn.execute("SELECT platform, username FROM sync_state")
    }
    c = ctx.cfg.classification
    return {
        "language": _setting(ctx, "language", "vi"),
        "chesscom_username": users.get("chesscom"),
        "lichess_username": users.get("lichess"),
        "has_lichess_token": ctx.has_lichess_token(),
        "classification": {"inaccuracy": c.inaccuracy, "mistake": c.mistake, "blunder": c.blunder},
    }


@router.get("/settings")
async def get_settings(ctx: Ctx) -> dict[str, Any]:
    return _settings_view(ctx)


@router.put("/settings")
async def put_settings(ctx: Ctx, body: SettingsBody) -> dict[str, Any]:
    if body.language is not None:
        _set_setting(ctx, "language", body.language)
    for platform, value in (("chesscom", body.chesscom_username), ("lichess", body.lichess_username)):
        if value is not None:
            ctx.sync.set_username(platform, value)
            if value.strip():
                ctx.sync.enqueue(platform)  # trùng job đang chờ thì tự bỏ qua
    if body.lichess_token is not None:
        ctx.set_lichess_token(body.lichess_token.strip() or None)
    return _settings_view(ctx)


# --- mục tiêu (M11) -----------------------------------------------------------------------------


class GoalBody(BaseModel):
    target_elo: int = Field(ge=100, le=3500)
    platform: Literal["chesscom", "lichess"]
    time_class: Literal["blitz", "rapid", "classical"]
    deadline: date
    minutes_per_week: int = Field(ge=10, le=10080)


def _current_elo(ctx: AppContext, platform: str, time_class: str) -> int | None:
    row = ctx.conn.execute(
        "SELECT rating FROM rating_history WHERE platform = ? AND time_class = ? ORDER BY date DESC LIMIT 1",
        (platform, time_class),
    ).fetchone()
    return int(row["rating"]) if row else None


def _goal_view(ctx: AppContext, row: Any) -> dict[str, Any]:
    target_lichess = to_lichess(row["target_elo"], row["platform"], row["time_class"], ctx.cfg)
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
        "current_elo": _current_elo(ctx, row["platform"], row["time_class"]),
        "target_lichess_elo": target_lichess,
        "target_band": band_for(target_lichess, ctx.cfg),
    }


def _benchmarks(ctx: AppContext) -> Benchmarks:
    return Benchmarks(
        BENCHMARKS_PATH, engine_version=ctx.engine_bg.version or None, depth=ctx.cfg.engine.metric_depth
    )


@router.get("/goals")
async def list_goals(ctx: Ctx) -> list[dict[str, Any]]:
    rows = ctx.conn.execute("SELECT * FROM goals WHERE status = 'active' ORDER BY id DESC").fetchall()
    return [_goal_view(ctx, r) for r in rows]


@router.post("/goals", status_code=201)
async def create_goal(ctx: Ctx, body: GoalBody) -> dict[str, Any]:
    if body.deadline <= datetime.now(UTC).date():
        raise AppError("invalid_deadline", "Thời hạn phải ở tương lai", status=400)
    # Ảnh chụp chỉ số ban đầu (không có ván nào thì mốc là lúc đặt mục tiêu).
    baseline = (
        take_snapshot(ctx.conn, ctx.cfg, platform=body.platform, time_class=body.time_class) or utcnow()
    )
    cur = ctx.conn.execute(
        "INSERT INTO goals (target_elo, platform, time_class, deadline, minutes_per_week, baseline_at,"
        " created_via, created_at) VALUES (?, ?, ?, ?, ?, ?, 'app', ?)",
        (body.target_elo, body.platform, body.time_class, body.deadline.isoformat(), body.minutes_per_week,
         baseline, utcnow()),
    )  # fmt: skip
    row = ctx.conn.execute("SELECT * FROM goals WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _goal_view(ctx, row)


def _goal_row(ctx: AppContext, goal_id: int) -> Any:
    row = ctx.conn.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone()
    if row is None:
        raise AppError("goal_not_found", f"Không có mục tiêu #{goal_id}", status=404)
    return row


@router.get("/goals/{goal_id}/gap")
async def goal_gap(ctx: Ctx, goal_id: int) -> dict[str, Any]:
    row = _goal_row(ctx, goal_id)
    result = gap_analysis(
        ctx.conn,
        ctx.cfg,
        _benchmarks(ctx),
        platform=row["platform"],
        time_class=row["time_class"],
        target_elo=row["target_elo"],
    )
    return {"goal_id": goal_id, **result}


@router.delete("/goals/{goal_id}")
async def abandon_goal(ctx: Ctx, goal_id: int) -> dict[str, Any]:
    _goal_row(ctx, goal_id)
    ctx.conn.execute("UPDATE goals SET status = 'abandoned' WHERE id = ?", (goal_id,))
    return {"goal_id": goal_id, "status": "abandoned"}
