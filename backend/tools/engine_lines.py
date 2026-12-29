"""Chạy Stockfish lúc hỏi cho công cụ: tối đa ``tools.engine_time_s`` mỗi thế cờ, cache theo FEN.

Dùng engine nền (``engine_bg``): lời gọi xen giữa các thế cờ của việc phân tích ván đang chạy (engine có
khóa), nên chỉ chờ tối đa một thế cờ. Thế cờ trong ván đã phân tích ưu tiên dùng kết quả đã lưu.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

import chess

from backend.core.errors import AppError
from backend.engine.stockfish import EngineUnavailable, Line
from backend.goals.metrics import Score, win_probability

if TYPE_CHECKING:
    from backend.context import AppContext

CACHE_SIZE = 256
_cache: OrderedDict[tuple[str, int, float], list[Line]] = OrderedDict()


def line_json(
    board: chess.Board, pv: Sequence[chess.Move], score: Score, ctx: AppContext, *, max_plies: int
) -> dict[str, Any]:
    """Một biến: SAN/UCI (tối đa ``max_plies``), điểm và xác suất thắng từ góc nhìn bên đi ở ``board``."""
    b = board.copy(stack=False)
    san: list[str] = []
    uci: list[str] = []
    for move in pv[:max_plies]:
        if move not in b.legal_moves:
            break
        san.append(b.san(move))
        uci.append(move.uci())
        b.push(move)
    return {"san": san, "uci": uci, "cp": score.cp, "mate": score.mate,
            "wp": round(win_probability(score, ctx.cfg.winprob), 1)}  # fmt: skip


async def analyse_position(
    ctx: AppContext, board: chess.Board, multipv: int, *, time_s: float | None = None
) -> list[Line]:
    """Top ``multipv`` biến, tối đa ``time_s`` giây (mặc định ``tools.engine_time_s``); có cache."""
    limit = ctx.cfg.tools.engine_time_s if time_s is None else time_s
    key = (board.fen(), multipv, limit)
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    if ctx.engine_error is not None:
        raise AppError("engine_unavailable", f"Stockfish không chạy: {ctx.engine_error}")
    try:
        lines: list[Line] = await ctx.engine_bg.analyse(
            board,
            depth=ctx.cfg.engine.display_depth,
            multipv=multipv,
            time_limit=limit,
        )
    except EngineUnavailable as exc:
        raise AppError("engine_unavailable", f"Stockfish không chạy: {exc}") from exc
    _cache[key] = lines
    if len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return lines
