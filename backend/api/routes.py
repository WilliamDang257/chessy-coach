"""Router REST của M2 cho giai đoạn 1 (tiền tố ``/api``)."""

from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import asdict
from datetime import date
from typing import Annotated, Any, Literal

import chess
from fastapi import APIRouter, Body, Depends, Query
from pydantic import BaseModel, Field

from backend import __version__
from backend.api.common import AppError, get_ctx, require_token
from backend.api.games_query import game_detail, list_games
from backend.coach.chat_pack import build_chat_pack
from backend.coach.questions import suggested_questions, user_language
from backend.coach.rules import coach_rules, project_instructions, prompt_list, rules_version
from backend.context import AppContext
from backend.core import updates
from backend.core.paths import mcp_launch
from backend.core.settings_store import get_setting, set_setting
from backend.db.database import schema_version, utcnow
from backend.engine.digest import get_digest
from backend.engine.service import USER_PRIORITY
from backend.goals import plan as plans
from backend.goals import service as goals_service
from backend.goals.benchmark_status import benchmark_status, benchmark_table
from backend.goals.metrics import TimeClass
from backend.openings import repertoire as repertoire_mod
from backend.profile import bookmarks, cards, move_notes
from backend.profile import mindset as mindset_profile
from backend.profile.overview import profile_overview
from backend.profile.prefs import coach_prefs
from backend.puzzles import store as puzzle_store
from backend.sync.service import import_pgn
from backend.tools.explain_tool import explain_in_game

log = logging.getLogger(__name__)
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


@router.get("/updates")
async def get_updates(ctx: Ctx, refresh: bool = False) -> dict[str, Any]:
    """Bản mới trên GitHub Releases; kiểm tra một lần mỗi phiên trừ khi ``refresh=true``."""
    if ctx.update_info is None or refresh:
        ctx.update_info = await updates.check_latest(
            ctx.http, ctx.cfg.updates, __version__, ctx.cfg.sync.user_agent
        )
    return {
        **ctx.update_info.public(),
        "can_install": updates.can_self_install(),
        "repo_url": f"https://github.com/{ctx.cfg.updates.repo}",
    }


@router.get("/updates/status")
async def update_status(ctx: Ctx) -> dict[str, Any]:
    """Tiến độ tải bản mới và kết quả lần cập nhật ngay trước phiên này (không gọi mạng)."""
    if not ctx.last_update_read:
        ctx.last_update_read = True
        if updates.can_self_install():
            ctx.last_update = updates.take_last_update(ctx.data_dir / "updates", ctx.cfg.updates, __version__)
    return {
        "downloaded": ctx.update_progress.downloaded,
        "total": ctx.update_progress.total,
        "last_update": asdict(ctx.last_update) if ctx.last_update else None,
    }


@router.post("/updates/install")
async def install_update(ctx: Ctx) -> dict[str, Any]:
    """Tải trình cài, chạy ở chế độ im lặng rồi đóng cửa sổ app; trình cài mở lại app khi xong."""
    if not updates.can_self_install():
        raise AppError("update_unsupported", "Chỉ bản cài đặt mới tự cập nhật được", status=409)
    info = ctx.update_info or await updates.check_latest(
        ctx.http, ctx.cfg.updates, __version__, ctx.cfg.sync.user_agent
    )
    path = await updates.download_installer(
        ctx.http, info, ctx.data_dir / "updates", ctx.cfg.sync.user_agent, ctx.update_progress
    )
    updates.launch_installer(path)
    log.info("update_installer_started", extra={"version": info.latest})
    updates.EXIT_FOR_UPDATE.set()
    return {"started": True, "version": info.latest}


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
        "display_time_per_position_s": cfg.engine.display_time_per_position_s,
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
        "new_per_day": cfg.review.new_per_day,
        "retention_pct": round(cfg.review.desired_retention * 100),
        "mastery_score": round(cfg.study.mastery_score),
        "mastery_days": round(cfg.study.mastery_days),
        "rep_min_times": cfg.repertoire.min_times,
        "rep_min_share_pct": round(cfg.repertoire.min_share * 100),
        "rep_max_move": (cfg.repertoire.max_plies + 1) // 2,
        "tablebase_pieces": cfg.tablebase.max_pieces,
    }


# --- ván cờ -------------------------------------------------------------------------


@router.get("/games")
async def games(
    ctx: Ctx,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    platform: Literal["chesscom", "lichess", "local"] | None = None,
    exclude_time_class: Annotated[list[TimeClass] | None, Query()] = None,
    bookmarked: bool = False,
    result: Literal["win", "draw", "loss"] | None = None,
    color: Literal["white", "black"] | None = None,
    q: Annotated[str, Query(max_length=100)] = "",
) -> dict[str, Any]:
    found = await ctx.db.read(
        lambda conn: list_games(
            conn,
            limit=limit,
            offset=offset,
            platform=platform,
            exclude_time_classes=exclude_time_class or (),
            bookmarked=bookmarked,
            result=result,
            color=color,
            query=q,
        )
    )
    for g in found["items"]:
        g["analysis_progress"] = _progress(ctx, g)
    return found


def _progress(ctx: AppContext, g: dict[str, Any]) -> dict[str, Any] | None:
    """Tiến độ ván đang phân tích: {stage: positions|mistakes, done, total}; None khi không chạy."""
    return ctx.analysis.progress.get(g["id"]) if g["analysis_status"] == "running" else None


@router.get("/games/{game_id}")
async def game(ctx: Ctx, game_id: int) -> dict[str, Any]:
    detail = await ctx.db.read(lambda conn: game_detail(conn, game_id))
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
    """Giải thích nước thứ ``ply`` theo Mẫu giải thích một nước (cùng dữ liệu với công cụ ``explain_move``
    mà Claude dùng): tỷ lệ thắng trước/sau, biến tốt nhất, 5 tầng, so với nước tốt nhất, tư duy, luyện tập."""
    return explain_in_game(ctx, game_id, ply, depth)


@router.get("/games/{game_id}/digest")
async def digest(ctx: Ctx, game_id: int, lang: Literal["vi", "en"] | None = None) -> dict[str, Any]:
    """Game digest (nguồn cho get_game) kèm câu hỏi gợi ý theo ngôn ngữ."""
    result = get_digest(ctx.conn, ctx.cfg, game_id)
    language = lang or user_language(ctx.conn)
    return {**result, "suggested_questions": suggested_questions(ctx.conn, ctx.cfg, result, language)}


@router.get("/games/{game_id}/chat-pack")
async def chat_pack(
    ctx: Ctx,
    game_id: int,
    lang: Literal["vi", "en"] | None = None,
    depth: Literal["short", "medium", "deep"] | None = None,
    ply: Annotated[int | None, Query(ge=1)] = None,
) -> dict[str, Any]:
    """Gói dữ liệu ván để chép vào chat AI bất kỳ (không MCP/API): hướng dẫn, digest, PGN, giải thích các nước
    sai nặng nhất của người dùng; ``ply`` = chỉ một nước. Mặc định ngôn ngữ và độ sâu theo cài đặt."""
    return build_chat_pack(ctx, game_id, lang=lang or user_language(ctx.conn), depth=depth, ply=ply)


@router.get("/games/{game_id}/notes")
async def game_notes(ctx: Ctx, game_id: int) -> list[dict[str, Any]]:
    """Ghi chú các phiên hỏi đáp của ván (Claude lưu qua save_session_note), mới nhất trước."""
    if not ctx.conn.execute("SELECT 1 FROM games WHERE id = ?", (game_id,)).fetchone():
        raise AppError("game_not_found", f"Không có ván #{game_id}", status=404)
    rows = ctx.conn.execute(
        "SELECT id, created_at, summary, lessons, review_plies, source FROM session_notes"
        " WHERE game_id = ? ORDER BY created_at DESC, id DESC",
        (game_id,),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "created_at": r["created_at"],
            "summary": r["summary"],
            "lessons": json.loads(r["lessons"] or "[]"),
            "review_plies": json.loads(r["review_plies"] or "[]"),
            "source": r["source"],
        }
        for r in rows
    ]


class MoveNoteIn(BaseModel):
    intent: move_notes.Intent | None = None
    confidence: move_notes.Confidence | None = None
    text: str | None = Field(default=None, max_length=10_000)  # giới hạn thật: notes.max_text_chars


class BookmarkIn(BaseModel):
    note: str | None = Field(default=None, max_length=10_000)  # giới hạn thật: notes.max_text_chars


@router.put("/games/{game_id}/bookmark")
async def put_bookmark(ctx: Ctx, game_id: int, body: BookmarkIn) -> dict[str, Any]:
    return bookmarks.save_bookmark(ctx.conn, ctx.cfg, game_id, note=body.note)


@router.delete("/games/{game_id}/bookmark")
async def delete_bookmark(ctx: Ctx, game_id: int) -> dict[str, Any]:
    return {"deleted": bookmarks.delete_bookmark(ctx.conn, game_id)}


@router.get("/games/{game_id}/move-notes")
async def game_move_notes(ctx: Ctx, game_id: int) -> list[dict[str, Any]]:
    return move_notes.list_notes(ctx.conn, game_id)


@router.put("/games/{game_id}/move-notes/{ply}")
async def put_move_note(ctx: Ctx, game_id: int, ply: int, body: MoveNoteIn) -> dict[str, Any]:
    return move_notes.save_note(ctx.conn, ctx.cfg, game_id, ply, **body.model_dump())


@router.delete("/games/{game_id}/move-notes/{ply}")
async def delete_move_note(ctx: Ctx, game_id: int, ply: int) -> dict[str, Any]:
    return {"deleted": move_notes.delete_note(ctx.conn, game_id, ply)}


@router.get("/move-notes/summary")
async def move_notes_summary(
    ctx: Ctx,
    platform: Literal["all", "chesscom", "lichess"] = "all",
    time_class: Literal["blitz", "rapid", "classical"] | None = None,
    games: Literal["30", "100", "all"] | None = None,
) -> dict[str, Any]:
    size = ctx.cfg.profile.default_games if games is None else (1_000_000 if games == "all" else int(games))
    return await ctx.db.read(
        lambda conn: move_notes.summary(conn, ctx.cfg, platform=platform, time_class=time_class, size=size)
    )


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


class CoachPrefsBody(BaseModel):
    explain_depth: Literal["short", "medium", "deep"] | None = None
    show_mindset: bool | None = None
    training_style: Literal["deep", "fast"] | None = None
    tone: Literal["direct", "encouraging"] | None = None


class UiPrefsBody(BaseModel):
    sidebar_collapsed: bool | None = None
    board_scale: float | None = Field(default=None, ge=0.5, le=1)  # so với cỡ lớn nhất vừa màn hình


UI_PREFS_DEFAULT = {"sidebar_collapsed": False, "board_scale": 1.0}


class SettingsBody(BaseModel):
    language: Literal["vi", "en"] | None = None
    theme: Literal["dark", "light", "system"] | None = None
    chesscom_username: str | None = Field(default=None, max_length=50)
    lichess_username: str | None = Field(default=None, max_length=50)
    lichess_token: str | None = Field(default=None, max_length=200)  # "" = xóa
    coach_prefs: CoachPrefsBody | None = None
    ui_prefs: UiPrefsBody | None = None


def _settings_view(ctx: AppContext) -> dict[str, Any]:
    users = {
        r["platform"]: r["username"] for r in ctx.conn.execute("SELECT platform, username FROM sync_state")
    }
    c = ctx.cfg.classification
    return {
        "language": get_setting(ctx.conn, "language", "vi"),
        "theme": get_setting(ctx.conn, "theme", "dark"),
        "chesscom_username": users.get("chesscom"),
        "lichess_username": users.get("lichess"),
        "has_lichess_token": ctx.has_lichess_token(),
        "classification": {"inaccuracy": c.inaccuracy, "mistake": c.mistake, "blunder": c.blunder},
        "coach_prefs": {k: v for k, v in coach_prefs(ctx.conn, ctx.cfg).items() if k != "language"},
        "ui_prefs": {**UI_PREFS_DEFAULT, **get_setting(ctx.conn, "ui_prefs", {})},
    }


@router.get("/settings")
async def get_settings(ctx: Ctx) -> dict[str, Any]:
    return _settings_view(ctx)


@router.get("/benchmark/status")
async def get_benchmark_status(ctx: Ctx) -> dict[str, Any]:
    """Bảng mức chuẩn đang cài và tiến trình phân tích của công cụ dựng bảng (nếu đang chạy)."""
    return benchmark_status(ctx.data_dir, ctx.cfg)


@router.get("/benchmarks")
async def get_benchmarks(
    ctx: Ctx, time_class: Literal["blitz", "rapid", "classical"] = "rapid"
) -> dict[str, Any]:
    """Trang Mức chuẩn: bảng p25/trung vị/p75 theo dải Elo của một thể thức (bảng mới nhất app đang dùng)."""
    return benchmark_table(ctx.cfg, ctx.engine_bg.version, time_class)


@router.put("/settings")
async def put_settings(ctx: Ctx, body: SettingsBody) -> dict[str, Any]:
    if body.language is not None:
        set_setting(ctx.conn, "language", body.language)
    if body.theme is not None:
        set_setting(ctx.conn, "theme", body.theme)
    if body.coach_prefs is not None:
        stored = get_setting(ctx.conn, "coach_prefs", {})
        stored.update(body.coach_prefs.model_dump(exclude_none=True))
        set_setting(ctx.conn, "coach_prefs", stored)
    if body.ui_prefs is not None:
        ui_prefs = get_setting(ctx.conn, "ui_prefs", {})
        ui_prefs.update(body.ui_prefs.model_dump(exclude_none=True))
        set_setting(ctx.conn, "ui_prefs", ui_prefs)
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


@router.get("/goals")
async def list_goals(ctx: Ctx) -> list[dict[str, Any]]:
    return goals_service.active_goals(ctx.conn, ctx.cfg)


@router.post("/goals", status_code=201)
async def create_goal(ctx: Ctx, body: GoalBody) -> dict[str, Any]:
    return goals_service.create_goal(ctx.conn, ctx.cfg, **body.model_dump(), created_via="app")


@router.get("/goals/{goal_id}/gap")
async def goal_gap(ctx: Ctx, goal_id: int) -> dict[str, Any]:
    version = ctx.engine_bg.version
    return await ctx.db.read(
        lambda conn: goals_service.goal_gap(conn, ctx.cfg, goal_id, engine_version=version)
    )


@router.delete("/goals/{goal_id}")
async def abandon_goal(ctx: Ctx, goal_id: int) -> dict[str, Any]:
    goals_service.goal_row(ctx.conn, goal_id)
    ctx.conn.execute("UPDATE goals SET status = 'abandoned' WHERE id = ?", (goal_id,))
    return {"goal_id": goal_id, "status": "abandoned"}


class PlanFocusBody(BaseModel):
    metric: str
    phase: Literal["all", "opening", "middlegame", "endgame"] = "all"
    puzzle_themes: list[str] = Field(max_length=5)
    suggested_count: int = Field(ge=0, le=1000)


class PlanBody(BaseModel):
    week_start: date | None = None
    focus: list[PlanFocusBody] = Field(min_length=1)
    note: str | None = Field(default=None, max_length=500)


@router.get("/goals/{goal_id}/plan")
async def goal_plan(ctx: Ctx, goal_id: int, week: date | None = None) -> dict[str, Any]:
    """Trọng tâm tuần; tuần hiện tại chưa có thì tạo từ kế hoạch tuần trước hoặc bộ chọn quy tắc."""
    version = ctx.engine_bg.version
    plan = await ctx.db.write(
        lambda conn: plans.current_plan(
            conn, ctx.cfg, goal_id, engine_version=version, week_start=week, create=week is None
        )
    )
    return {"plan": plan}


@router.get("/goals/{goal_id}/plan/proposal")
async def goal_plan_proposal(ctx: Ctx, goal_id: int) -> dict[str, Any]:
    version = ctx.engine_bg.version
    return await ctx.db.read(
        lambda conn: plans.propose(
            conn, ctx.cfg, goal_id, engine_version=version, week_start=plans.this_week()
        )
    )


@router.put("/goals/{goal_id}/plan")
async def save_goal_plan(ctx: Ctx, goal_id: int, body: PlanBody) -> dict[str, Any]:
    focus = [f.model_dump() for f in body.focus]
    week = body.week_start or plans.this_week()
    return plans.save_plan(ctx.conn, ctx.cfg, goal_id, week, focus, author="app", note=body.note)


@router.get("/goals/{goal_id}/progress")
async def goal_progress(
    ctx: Ctx, goal_id: int, period: Literal["week", "month", "all"] = "week"
) -> dict[str, Any]:
    version = ctx.engine_bg.version
    return await ctx.db.read(
        lambda conn: plans.progress(conn, ctx.cfg, goal_id, period=period, engine_version=version)
    )


@router.get("/improve")
async def improve(ctx: Ctx, goal_id: int | None = None) -> dict[str, Any]:
    """Trang Cải thiện: điểm yếu xếp hạng, trọng tâm tuần, thẻ ôn đến hạn, nút repertoire yếu."""
    version = ctx.engine_bg.version

    def compute(conn: sqlite3.Connection) -> dict[str, Any]:
        goals = goals_service.active_goals(conn, ctx.cfg)
        goal = next((g for g in goals if goal_id is None or g["goal_id"] == goal_id), None)
        due = cards.due_cards(conn, ctx.cfg.review, limit=0)
        return {
            "goal": goal,
            "weaknesses": None
            if goal is None
            else plans.weaknesses(
                conn, ctx.cfg, goal["goal_id"], engine_version=version, limit=ctx.cfg.plan.improve_weaknesses
            ),
            "plan": None,
            "review": {k: due[k] for k in ("due_count", "new_waiting", "total", "next_due")},
            "repertoire_weak": repertoire_mod.weak_nodes(conn, ctx.book),
            "repertoire": repertoire_mod.summary(conn, ctx.cfg),
            "puzzles_imported": puzzle_store.store_state(conn) is not None,
            "mindset": mindset_profile.profile(conn, ctx.cfg),
        }

    out = await ctx.db.read(compute)
    if out["goal"] is not None:
        found = int(out["goal"]["goal_id"])
        out["plan"] = await ctx.db.write(
            lambda conn: plans.current_plan(conn, ctx.cfg, found, engine_version=version)
        )
    return out


# --- puzzle (M6, M9) ---------------------------------------------------------------------------------------


class PuzzleImportIn(BaseModel):
    source: str | None = None  # URL hoặc đường dẫn file .csv/.csv.zst; mặc định puzzles.url


class AttemptIn(BaseModel):
    solved: bool
    revealed: bool = False
    seconds: float | None = Field(default=None, ge=0)


@router.get("/puzzles/status")
async def puzzle_status(ctx: Ctx) -> dict[str, Any]:
    return ctx.puzzles.status(puzzle_store.store_state(ctx.conn))


@router.post("/puzzles/import")
async def puzzle_import(ctx: Ctx, body: PuzzleImportIn | None = None) -> dict[str, Any]:
    started = ctx.puzzles.start(body.source if body else None)
    return {"started": started, **ctx.puzzles.status(puzzle_store.store_state(ctx.conn))}


@router.post("/puzzles/import/cancel")
async def puzzle_import_cancel(ctx: Ctx) -> dict[str, Any]:
    ctx.puzzles.cancel()
    return {"cancelled": True}


@router.get("/puzzles/ratings")
async def puzzle_ratings(ctx: Ctx) -> list[dict[str, Any]]:
    return puzzle_store.ratings(ctx.conn)


def _csv(value: str | None) -> tuple[str, ...]:
    return tuple(x for x in (value or "").split(",") if x)


@router.get("/puzzles")
async def puzzles(
    ctx: Ctx,
    themes: str | None = None,
    exclude: str | None = None,
    rating_min: int | None = None,
    rating_max: int | None = None,
    count: Annotated[int | None, Query(ge=1, le=50)] = None,
) -> dict[str, Any]:
    """Bộ puzzle theo chủ đề (giao), loại chủ đề, khoảng Elo (mặc định Elo nhóm ± rating_window)."""
    if not (puzzle_store.store_state(ctx.conn) or {}).get("count"):
        raise AppError("puzzles_not_imported", "Kho puzzle chưa được nạp")
    f = puzzle_store.PuzzleFilter(_csv(themes), _csv(exclude), rating_min, rating_max, count)
    return await ctx.db.read(lambda conn: puzzle_store.select_puzzles(conn, ctx.cfg.puzzles, f))


@router.post("/puzzles/{puzzle_id}/attempt")
async def puzzle_attempt(ctx: Ctx, puzzle_id: str, body: AttemptIn) -> dict[str, Any]:
    """Ghi lượt giải; giải sai hoặc xem đáp án thì puzzle vào lịch ôn FSRS."""
    result = puzzle_store.record_attempt(
        ctx.conn, ctx.cfg.puzzles, puzzle_id, solved=body.solved, seconds=body.seconds, revealed=body.revealed
    )
    result["card_id"] = None if result["solved"] else cards.puzzle_card(ctx.conn, puzzle_id)
    return result


# --- repertoire (M5) ------------------------------------------------------------------------------------


class RepertoireStatusIn(BaseModel):
    status: Literal["pinned", "removed"] | None


@router.get("/repertoire")
async def repertoire(ctx: Ctx, weak: bool = False) -> list[dict[str, Any]]:
    """Repertoire suy ra từ ván; ``weak=true``: chỉ các nước quen dùng mà engine đánh giá yếu."""
    return await ctx.db.read(lambda conn: repertoire_mod.list_nodes(conn, weak_only=weak))


@router.post("/repertoire/rebuild")
async def repertoire_rebuild(ctx: Ctx) -> dict[str, Any]:
    await ctx.repertoire.refresh()
    return {"nodes": len(await ctx.db.read(repertoire_mod.list_nodes))}


@router.put("/repertoire/{node_id}")
async def repertoire_status(ctx: Ctx, node_id: int, body: RepertoireStatusIn) -> dict[str, Any]:
    """Ghim (job tính lại không ghi đè), bỏ (ẩn và tạm ẩn thẻ ôn) hoặc trả về theo suy luận."""
    return repertoire_mod.set_status(ctx.conn, node_id, body.status)


# --- thẻ ôn FSRS (M9) ---------------------------------------------------------------------------------------


class CardAnswerIn(BaseModel):
    correct: bool
    rating: Literal["hard", "good", "easy"] | None = None
    seconds: float | None = Field(default=None, ge=0)


class CardIn(BaseModel):
    game_id: int
    ply: int = Field(ge=1)


@router.get("/training/due")
async def training_due(
    ctx: Ctx,
    limit: Annotated[int | None, Query(ge=1, le=100)] = None,
    kind: Literal["mistake", "opening", "puzzle"] | None = None,
) -> dict[str, Any]:
    count = limit or ctx.cfg.review.due_limit
    return await ctx.db.read(lambda conn: cards.due_cards(conn, ctx.cfg.review, limit=count, kind=kind))


@router.post("/training/cards")
async def training_add_card(ctx: Ctx, body: CardIn) -> dict[str, Any]:
    """Nút “Thêm vào thẻ ôn” ở trang ván."""
    card_id = cards.card_for_ply(ctx.conn, body.game_id, body.ply, "user")
    if card_id is None:
        raise AppError("invalid_ply", "Chỉ tạo thẻ cho nước của bạn trong ván đã phân tích")
    return {"card_id": card_id}


class DrillIn(BaseModel):
    threat: str | None = Field(default=None, pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$")
    candidates: list[str] = Field(default_factory=list, max_length=3)
    move: str = Field(pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$")
    safety: str | None = Field(default=None, pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$")
    seconds: float | None = Field(default=None, ge=0)


@router.post("/training/{card_id}/drill")
async def training_drill(ctx: Ctx, card_id: int, body: DrillIn) -> dict[str, Any]:
    """Chế độ luyện tư duy cho thẻ sai lầm: chấm 4 bước (đe dọa, ứng viên, nước, an toàn) và ghi lượt ôn."""
    return mindset_profile.grade_drill(ctx.conn, ctx.cfg, card_id, **body.model_dump())


class FeedbackIn(BaseModel):
    verdict: Literal["confirm", "reject", "relabel"] | None
    label: str | None = None
    note: str | None = Field(default=None, max_length=500)


@router.post("/mistakes/{mistake_id}/mindset-feedback")
async def mindset_feedback(ctx: Ctx, mistake_id: int, body: FeedbackIn) -> dict[str, Any]:
    return mindset_profile.set_feedback(
        ctx.conn, mistake_id, verdict=body.verdict, label=body.label, note=body.note
    )


@router.get("/profile")
async def profile_view(
    ctx: Ctx,
    platform: Literal["all", "chesscom", "lichess"] = "all",
    time_class: Literal["blitz", "rapid", "classical"] | None = None,
    games: Literal["30", "100", "all"] | None = None,
) -> dict[str, Any]:
    """Trang Hồ sơ."""
    window = None if games is None else (0 if games == "all" else int(games))
    bench = goals_service.benchmarks(ctx.cfg, ctx.engine_bg.version)
    return await ctx.db.read(
        lambda conn: profile_overview(
            conn, ctx.cfg, bench, platform=platform, time_class=time_class, games=window
        )
    )


@router.get("/mindset/profile")
async def mindset_profile_view(ctx: Ctx) -> dict[str, Any]:
    return await ctx.db.read(lambda conn: mindset_profile.profile(conn, ctx.cfg))


@router.post("/training/{card_id}/answer")
async def training_answer(ctx: Ctx, card_id: int, body: CardAnswerIn) -> dict[str, Any]:
    """Ghi kết quả ôn (FSRS). Thẻ puzzle còn cập nhật Elo puzzle (lượt giải nguồn ``review``)."""
    result = cards.answer_card(
        ctx.conn, ctx.cfg.review, card_id, correct=body.correct, seconds=body.seconds, rating=body.rating
    )
    row = ctx.conn.execute("SELECT puzzle_id FROM review_cards WHERE id = ?", (card_id,)).fetchone()
    if row["puzzle_id"] is not None:
        attempt = puzzle_store.record_attempt(
            ctx.conn,
            ctx.cfg.puzzles,
            row["puzzle_id"],
            solved=body.correct,
            seconds=body.seconds,
            revealed=False,
            source="review",
        )
        result["ratings"] = attempt["ratings"]
    return result


@router.delete("/training/{card_id}")
async def training_suspend(ctx: Ctx, card_id: int) -> dict[str, Any]:
    cards.suspend_card(ctx.conn, card_id)
    return {"card_id": card_id, "suspended": True}


# --- công cụ (M3 MCP server và chat trong app) ------------------------------------------------------------


@router.get("/tools")
async def tools(ctx: Ctx, lang: Literal["vi", "en"] | None = None) -> dict[str, Any]:
    """Schema các công cụ và mẫu câu lệnh (MCP server công bố nguyên danh sách này cho Claude)."""
    language = lang or user_language(ctx.conn)
    return {
        "tools": ctx.tools.schemas(),
        "prompts": prompt_list(language),
        "instructions": project_instructions(language),
        "rules_version": rules_version(),
    }


@router.get("/coach/rules")
async def get_coach_rules(ctx: Ctx, lang: Literal["vi", "en"] | None = None) -> dict[str, Any]:
    """Bộ quy tắc AI coach: bản rút gọn (Project instructions) và bản đầy đủ, kèm phiên bản."""
    language = lang or user_language(ctx.conn)
    full, full_lang = coach_rules(language)
    return {
        "rules_version": rules_version(),
        "language": language,
        "project_instructions": project_instructions(language),
        "coach_rules": full,
        "coach_rules_language": full_lang,
        "mcp_server": mcp_launch(ctx.data_dir),
    }


@router.post("/tools/{name}")
async def call_tool(
    ctx: Ctx, name: str, args: Annotated[dict[str, Any] | None, Body()] = None
) -> dict[str, Any]:
    """Chạy một công cụ. Lỗi của công cụ trả HTTP 200 với ``{"error": ...}`` để Claude đọc và tự sửa."""
    return await ctx.tools.call(ctx, name, args, caller="mcp")
