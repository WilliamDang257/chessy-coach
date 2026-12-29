"""17 công cụ của chess coach (docs/Chess_coach_app_description.md, mục "Công cụ MCP").

Mô tả viết tiếng Anh, ngắn (định nghĩa công cụ tốn token ở mọi lượt hỏi). Kết quả là sự kiện có cấu trúc;
không có nước đi hay đánh giá nào do LLM tính. Công cụ chưa làm trong phiên bản này có ``handler=None``
và trả ``not_implemented``.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field, model_validator

from backend.coach.questions import suggested_questions, user_language
from backend.engine.digest import get_digest
from backend.goals import plan as plans
from backend.goals import service as goals_service
from backend.profile import move_notes
from backend.tools import handlers
from backend.tools.explain_tool import explain_fen, explain_in_game
from backend.tools.game_facts import compact_pgn, load_game, move_number
from backend.tools.registry import Params, Tool
from backend.tools.verify_line import verify_line

if TYPE_CHECKING:
    from backend.context import AppContext

Depth = Literal["short", "medium", "deep"]
KnowledgePart = Literal["opening", "stats", "books", "tablebase"]


# --- tham số -------------------------------------------------------------------------------------------


class NoParams(Params):
    pass


class SetGoal(Params):
    target_elo: int = Field(ge=100, le=3500)
    platform: Literal["chesscom", "lichess"]
    time_class: Literal["blitz", "rapid", "classical"]
    deadline: date = Field(description="YYYY-MM-DD, in the future")
    minutes_per_week: int = Field(ge=10, le=10080)


class GoalRef(Params):
    goal_id: int


class FocusItem(Params):
    metric: str
    phase: Literal["all", "opening", "middlegame", "endgame"] = "all"
    puzzle_themes: list[str] = Field(max_length=5)
    suggested_count: int = Field(ge=1, le=1000)


class SavePlan(Params):
    goal_id: int
    week_start: date
    focus: list[FocusItem] = Field(min_length=1, max_length=5)
    note: str | None = Field(default=None, max_length=500)


class GetProgress(Params):
    goal_id: int
    period: Literal["week", "month", "all"] = "week"


class GetGame(Params):
    game_id: int
    full: bool = Field(default=False, description="true = full PGN instead of the digest")


class ListMistakes(Params):
    game_id: int
    limit: int | None = Field(default=None, ge=1, le=10)


class MindsetUpdate(Params):
    ply: int = Field(ge=1)
    verdict: Literal["confirm", "reject", "relabel"]
    label: str | None = None
    note: str | None = Field(default=None, max_length=500)


class SaveSessionNote(Params):
    game_id: int
    summary: str = Field(min_length=1, max_length=2000)
    lessons: list[str] = Field(max_length=10)
    review_plies: list[int] = Field(default_factory=list, max_length=10)
    asked_questions: list[str] = Field(default_factory=list, max_length=20)
    mindset_updates: list[MindsetUpdate] = Field(default_factory=list, max_length=10)


class PositionRef(Params):
    """Thế cờ: ``game_id`` + ``ply`` (trước nước thứ ply) hoặc ``fen``."""

    game_id: int | None = None
    ply: int | None = Field(default=None, ge=1)
    fen: str | None = None

    @model_validator(mode="after")
    def _one_position(self) -> PositionRef:
        if (self.fen is None) == (self.game_id is None):
            raise ValueError("give either fen, or game_id + ply")
        if self.game_id is not None and self.ply is None:
            raise ValueError("ply is required with game_id")
        return self


class GetEngineLines(PositionRef):
    move: str | None = Field(default=None, description="UCI or SAN; adds its evaluation and win% drop")
    n: int = Field(default=3, ge=1, le=5)


class ExplainMove(PositionRef):
    """game_id + ply = the ply-th move of the game; fen + move = a move from any position."""

    move: str | None = Field(default=None, description="required with fen (UCI or SAN)")
    depth: Depth = "medium"

    @model_validator(mode="after")
    def _move_with_fen(self) -> ExplainMove:
        if self.fen is not None and self.move is None:
            raise ValueError("move is required with fen")
        return self


class CompareOpenings(Params):
    openings: list[str] = Field(min_length=2, max_length=3, description="name, ECO or SAN move list")
    elo_band: str | None = None


class VerifyLine(Params):
    moves: list[str] = Field(min_length=1, max_length=30, description="SAN")
    fen: str | None = None


class DetectMotifs(Params):
    fen: str
    line: list[str] = Field(min_length=1, max_length=8, description="UCI or SAN, from fen")


class LookupKnowledge(Params):
    fen: str | None = None
    question: str | None = Field(default=None, max_length=500)
    parts: list[KnowledgePart] = Field(default_factory=lambda: list[KnowledgePart](["opening"]))
    elo_band: str | None = None


class PlayerProfile(Params):
    platform: Literal["chesscom", "lichess"] | None = None


class GameRef(Params):
    game_id: int


class GetPuzzles(Params):
    """Thiếu khoảng Elo: dùng Elo puzzle của nhóm chủ đề ± puzzles.rating_window."""

    themes: list[str] = Field(default_factory=list, max_length=5)
    rating_min: int | None = Field(default=None, ge=400, le=3500)
    rating_max: int | None = Field(default=None, ge=400, le=3500)
    count: int = Field(default=5, ge=1, le=20)


# --- xử lý ---------------------------------------------------------------------------------------------


async def get_current_view(ctx: AppContext, _: NoParams) -> dict[str, Any]:
    row = ctx.conn.execute(
        "SELECT kind, ref_id, ply, fen, updated_at FROM current_view WHERE id = 1"
    ).fetchone()
    if row is None:
        return {"view": None, "hint": "Nothing open in the app; ask the user to open a game"}
    view: dict[str, Any] = dict(row)
    if row["kind"] == "game" and row["ref_id"] and row["ply"]:
        game = load_game(ctx.conn, int(row["ref_id"]))
        ply = int(row["ply"])  # số nước đã đi: thế cờ đang xem là sau nước thứ ply
        if 1 <= ply <= len(game.moves):
            before = game.board_before(ply)
            move = game.moves[ply - 1]
            view["game_id"] = int(row["ref_id"])
            view["last_move"] = {"number": move_number(ply), "san": before.san(move), "uci": move.uci()}
            a = ctx.conn.execute(
                "SELECT class, wp_drop, wp_played, is_user_move FROM move_analysis"
                " WHERE game_id = ? AND ply = ?",
                (game.row["id"], ply),
            ).fetchone()
            if a:
                # xác suất thắng sau nước vừa đi, góc nhìn người dùng
                wp = a["wp_played"] if a["is_user_move"] else 100 - a["wp_played"]
                view["last_move"].update(
                    {"class": a["class"]}, wp_drop=a["wp_drop"], user_win_pct=round(wp, 1)
                )
    return view


async def list_mistakes(ctx: AppContext, p: ListMistakes) -> dict[str, Any]:
    game = load_game(ctx.conn, p.game_id)
    limit = p.limit or ctx.cfg.tools.mistakes_default
    rows = ctx.conn.execute(
        "SELECT m.ply, m.kind, m.phase, m.motif, m.mindset, m.mindset_confidence, a.wp_drop, a.best_uci"
        " FROM mistakes m JOIN move_analysis a ON a.game_id = m.game_id AND a.ply = m.ply"
        " WHERE m.game_id = ? ORDER BY a.wp_drop DESC, m.ply LIMIT ?",
        (p.game_id, limit),
    ).fetchall()
    if game.row["analysis_status"] != "done":
        return {"game_id": p.game_id, "analysis_status": game.row["analysis_status"], "mistakes": []}
    out = []
    for r in rows:
        before = game.board_before(r["ply"])
        item: dict[str, Any] = {
            "ply": r["ply"],
            "number": move_number(r["ply"]),
            "san": before.san(game.moves[r["ply"] - 1]),
            "best_san": before.san(before.parse_uci(r["best_uci"])),
            "kind": r["kind"],
            "phase": r["phase"],
            "wp_drop": round(r["wp_drop"], 1),
        }
        if r["motif"]:
            item["motif"] = r["motif"]
        if r["mindset"]:
            item["mindset"] = {"label": r["mindset"], "confidence": r["mindset_confidence"]}
        if note := move_notes.note_at(ctx.conn, p.game_id, r["ply"]):
            item["user_note"] = note
        out.append(item)
    out.sort(key=lambda m: m["ply"])
    return {"game_id": p.game_id, "mistakes": out}


async def get_game(ctx: AppContext, p: GetGame) -> dict[str, Any]:
    if p.full:
        game = load_game(ctx.conn, p.game_id)
        return {"game_id": p.game_id, "platform": game.row["platform"], "color": game.row["color"],
                "pgn": compact_pgn(game)}  # fmt: skip
    digest = get_digest(ctx.conn, ctx.cfg, p.game_id)
    if digest.get("analysis_status") != "done":
        digest["hint"] = "Not analysed yet, numbers missing: ask the user to analyse the game in the app."
    questions = suggested_questions(ctx.conn, ctx.cfg, digest, user_language(ctx.conn))
    out = {k: v for k, v in digest.items() if k != "signals"}
    return {**out, "suggested_questions": questions}


async def explain_move(ctx: AppContext, p: ExplainMove) -> dict[str, Any]:
    if p.game_id is not None:
        assert p.ply is not None
        return explain_in_game(ctx, p.game_id, p.ply, p.depth)
    assert p.fen is not None and p.move is not None
    return await explain_fen(ctx, p.fen, p.move, p.depth)


async def set_goal(ctx: AppContext, p: SetGoal) -> dict[str, Any]:
    goal = goals_service.create_goal(ctx.conn, ctx.cfg, **p.model_dump(), created_via="claude")
    return {**goal, "next": "call get_gap_analysis with this goal_id"}


async def get_gap_analysis(ctx: AppContext, p: GoalRef) -> dict[str, Any]:
    version = ctx.engine_bg.version
    return await ctx.db.read(
        lambda conn: goals_service.goal_gap(conn, ctx.cfg, p.goal_id, engine_version=version)
    )


async def save_plan(ctx: AppContext, p: SavePlan) -> dict[str, Any]:
    focus = [f.model_dump() for f in p.focus]
    return plans.save_plan(ctx.conn, ctx.cfg, p.goal_id, p.week_start, focus, author="claude", note=p.note)


async def get_progress(ctx: AppContext, p: GetProgress) -> dict[str, Any]:
    version = ctx.engine_bg.version
    return await ctx.db.read(
        lambda conn: plans.progress(conn, ctx.cfg, p.goal_id, period=p.period, engine_version=version)
    )


def build_tools() -> list[Tool]:
    """Thứ tự theo nhóm như bảng công cụ trong tài liệu."""
    return [
        Tool("set_goal", "goals", "Create a rating goal; returns goal_id, current rating and target band.",
             SetGoal, set_goal),
        Tool("get_gap_analysis", "goals",
             "Skill metrics vs. the target rating band (median, p25-p75), priorities, top weaknesses.",
             GoalRef, get_gap_analysis),
        Tool("save_plan", "goals", "Save the weekly training focus; rejects plans over the time budget.",
             SavePlan, save_plan),
        Tool("get_progress", "goals", "Metric trends, ratings and training done vs. plan for a goal.",
             GetProgress, get_progress),
        Tool("get_current_view", "session",
             "What the user is looking at in the app now: game, ply, FEN, last move and its class.",
             NoParams, get_current_view),
        Tool("get_game", "session",
             "Game digest: opening, eval curve, turning points, suggested questions. full=true for PGN.",
             GetGame, get_game),
        Tool("list_mistakes", "session",
             "Biggest mistakes of the user in a game: move, win% drop, best move, motif, mindset label.",
             ListMistakes, list_mistakes),
        Tool("save_session_note", "session",
             "Save lessons of a game session; review_plies become review cards; records asked questions.",
             SaveSessionNote, handlers.save_session_note),
        Tool("get_engine_lines", "analysis",
             "Stockfish top lines (<= 8 plies) for a position; with move, its evaluation and win% drop.",
             GetEngineLines, handlers.get_engine_lines),
        Tool("explain_move", "analysis",
             "Facts for explaining one move (direct, tactical, positional, plan, principle) + mindset; "
             "follow presentation.sections.",
             ExplainMove, explain_move),
        Tool("compare_openings", "knowledge", "Side-by-side statistics of 2-3 openings.",
             CompareOpenings, None),
        Tool("verify_line", "knowledge",
             "Check a SAN line: legality, opening names, popularity, engine verdict, first bad move.",
             VerifyLine, verify_line),
        Tool("detect_motifs", "analysis", "Tactical motifs in a line from a position (pieces and squares).",
             DetectMotifs, handlers.detect_motifs),
        Tool("lookup_knowledge", "knowledge",
             "Opening name/ECO and theory exit for a position; Lichess move statistics when available.",
             LookupKnowledge, handlers.lookup_knowledge),
        Tool("get_player_profile", "personal",
             "Main weaknesses, worst openings, rating history; coach_prefs and rules_version.",
             PlayerProfile, handlers.get_player_profile),
        Tool("compare_with_past", "personal",
             "Earlier games with the same opening or the same mistake motif, and how often it repeats.",
             GameRef, handlers.compare_with_past),
        Tool("get_puzzles", "personal", "Puzzles by Lichess theme (all must match) near the user's rating.",
             GetPuzzles, handlers.get_puzzles),
    ]  # fmt: skip
