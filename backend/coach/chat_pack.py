"""Gói dữ liệu ván cho chat AI bất kỳ: chế độ "Chép cho AI chat", không cần MCP hay API key.

Người dùng chép gói (hoặc tải file .md) rồi dán vào claude.ai, ChatGPT, Gemini... Gói tự chứa mọi số liệu
AI cần: hướng dẫn huấn luyện viên (``backend/coach/rules/chat_pack.{lang}.md``), thông tin ván và game digest,
PGN gọn, và ``explain_move`` đầy đủ cho các nước sai nặng nhất của người dùng (hoặc một nước được chọn), kèm
FEN trước nước và đồng hồ. Backend chỉ gom dữ liệu (cùng nguồn với công cụ MCP); giao diện dựng văn bản
markdown theo ngôn ngữ, dùng chung bộ diễn đạt sự kiện với bảng Giải thích.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from backend.coach.questions import Lang, suggested_questions
from backend.coach.rules import chat_pack_instructions
from backend.engine.digest import get_digest
from backend.profile.prefs import coach_prefs
from backend.tools.explain_tool import Depth, explain_in_game
from backend.tools.game_facts import compact_pgn, load_game

if TYPE_CHECKING:
    from backend.context import AppContext


def pack_plies(ctx: AppContext, game_id: int) -> list[int]:
    """Nước sai của người dùng (mistake/blunder, bỏ lỡ đòn) mất nhiều % thắng nhất, theo thứ tự nước."""
    rows = ctx.conn.execute(
        "SELECT ply FROM move_analysis WHERE game_id = ? AND is_user_move = 1"
        " AND (class IN ('mistake', 'blunder') OR missed_tactic = 1)"
        " ORDER BY wp_drop DESC, ply LIMIT ?",
        (game_id, ctx.cfg.digest.chat_pack_moves),
    ).fetchall()
    return sorted(r["ply"] for r in rows)


def build_chat_pack(
    ctx: AppContext, game_id: int, *, lang: Lang, depth: Depth | None = None, ply: int | None = None
) -> dict[str, Any]:
    """Gói cả ván (``ply`` = None) hoặc một nước. Ván chưa phân tích: thông tin chung, PGN, không nước."""
    conn, cfg = ctx.conn, ctx.cfg
    game = load_game(conn, game_id)
    if ply is not None:
        game.board_before(ply)  # kiểm tra ply hợp lệ (AppError invalid_ply)
    prefs = coach_prefs(conn, cfg)
    depth = depth or prefs["explain_depth"]
    full = get_digest(conn, cfg, game_id)
    digest = {k: v for k, v in full.items() if k != "signals"}  # signals chỉ dùng để chọn câu hỏi
    analyzed = digest.get("analysis_status") == "done"

    clocks = {
        r["ply"]: r["clock_ms"]
        for r in conn.execute("SELECT ply, clock_ms FROM move_analysis WHERE game_id = ?", (game_id,))
    }
    plies = [ply] if ply is not None else (pack_plies(ctx, game_id) if analyzed else [])
    moves = []
    for p in plies:
        item = explain_in_game(ctx, game_id, p, depth)
        if not prefs["show_mindset"]:
            item.pop("mindset", None)
        item["fen_before"] = game.board_before(p).fen()
        if clocks.get(p) is not None:
            item["clock_ms"] = clocks[p]
        moves.append(item)

    pack: dict[str, Any] = {
        "scope": "move" if ply is not None else "game",
        "game_id": game_id,
        "language": lang,
        "depth": depth,
        "instructions": chat_pack_instructions(lang),
        "game": digest,
        "pgn": compact_pgn(game),
        "moves": moves,
    }
    if ply is None and analyzed:
        pack["suggested_questions"] = suggested_questions(conn, cfg, full, lang)
    return pack
