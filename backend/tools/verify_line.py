"""Công cụ ``verify_line``: kiểm tra một chuỗi nước trước khi Claude nêu ra (quy tắc G2 của coach).

Trả từng nước có hợp lệ không, tên khai cuộc, độ phổ biến (Lichess Explorer, nếu có token), đánh giá Stockfish
ở cuối chuỗi và nước đầu tiên bị engine coi là sai. Nước không hợp lệ là kết quả, không phải lỗi: phần chuỗi
trước đó vẫn được kiểm tra. Thiếu engine hoặc Explorer thì chỉ mục đó báo lỗi.
"""

from __future__ import annotations

import asyncio
import re
from typing import TYPE_CHECKING, Any

import chess

from backend.core.errors import AppError
from backend.core.secrets_store import LICHESS_TOKEN
from backend.engine.analysis import terminal_score
from backend.engine.stockfish import Line
from backend.goals.metrics import Score, classify_move, win_probability
from backend.openings.explorer import explorer_stats
from backend.tools.engine_lines import analyse_position, line_json
from backend.tools.game_facts import parse_fen, parse_move

if TYPE_CHECKING:
    from backend.context import AppContext
    from backend.tools.catalog import VerifyLine

BAD_CLASSES = ("mistake", "blunder")
_MOVE_NUMBER = re.compile(r"^\d+\.+\s*")  # "1.e4", "3...Nf6"


def _number(board: chess.Board) -> str:
    return f"{board.fullmove_number}." + ("" if board.turn == chess.WHITE else "..")


def _openings(ctx: AppContext, boards: list[chess.Board]) -> dict[str, Any]:
    """Tên khai cuộc mỗi khi đổi, và nửa nước đầu tiên ra khỏi cây khai cuộc."""
    names: list[dict[str, Any]] = []
    left: int | None = None
    for ply, board in enumerate(boards[1:], start=1):
        node = ctx.book.lookup(board)
        if node is None:
            left = left or ply
        elif node.named and (not names or names[-1]["name"] != node.name):
            names.append({"ply": ply, "eco": node.eco, "name": node.name})
    return {"names": names, "left_theory_ply": left}


async def _popularity(
    ctx: AppContext, boards: list[chess.Board], items: list[dict[str, Any]]
) -> dict[str, Any]:
    """Ghi ``share`` (tỷ lệ ván chọn nước này; None = ngoài các nước hay gặp) vào từng nước đầu chuỗi."""
    checked = 0
    for board, item in zip(boards, items[: ctx.cfg.tools.verify_popularity_plies], strict=False):
        try:
            stats = await explorer_stats(
                ctx.conn,
                ctx.http,
                ctx.cfg,
                token=ctx.secrets.get(LICHESS_TOKEN),
                fen=board.fen(),
                elo_band=None,
            )
        except AppError as exc:
            return {"checked_plies": checked, "error": {"code": exc.code, "message": exc.message}}
        if not stats["games"]:
            break
        found = next((m for m in stats["moves"] if m["san"] == item["san"]), None)
        item["share"] = round(found["games"] / stats["games"], 3) if found else None
        checked += 1
    return {"checked_plies": checked, "source": "lichess"}


async def _evaluate(ctx: AppContext, boards: list[chess.Board]) -> list[Score | Line]:
    """Đánh giá mọi thế cờ của chuỗi. Xếp hết vào hàng của engine một lượt: việc phân tích ván đang chạy nền
    chỉ xen vào trước, không xen giữa từng thế cờ."""

    async def one(board: chess.Board) -> Score | Line:
        # Chỉ hết nước đi mới dừng: hòa do lặp thế, luật 75 nước hay thiếu quân có thể nằm giữa chuỗi.
        if not any(board.legal_moves):
            done = terminal_score(board)
            assert done is not None
            return done
        lines = await analyse_position(ctx, board, 1, time_s=ctx.cfg.tools.verify_time_s)
        if not lines:
            raise AppError("engine_unavailable", "Stockfish không trả kết quả")
        return lines[0]

    results = await asyncio.gather(*(one(b) for b in boards), return_exceptions=True)
    out: list[Score | Line] = []
    for r in results:
        if isinstance(r, BaseException):
            raise r
        out.append(r)
    return out


def _judge(
    ctx: AppContext,
    boards: list[chess.Board],
    moves: list[chess.Move],
    items: list[dict[str, Any]],
    evals: list[Score | Line],
) -> dict[str, Any]:
    """Phân loại từng nước như trong ván; trả đánh giá cuối chuỗi và nước mistake/blunder đầu tiên."""
    cfg = ctx.cfg
    first_bad: dict[str, Any] | None = None
    for k, (move, item) in enumerate(zip(moves, items, strict=True)):
        before, after = evals[k], evals[k + 1]
        assert isinstance(before, Line)  # còn nước đi thì thế cờ chưa kết thúc
        is_best = bool(before.pv) and before.pv[0] == move
        wp_best = win_probability(before.score, cfg.winprob)
        score = after.score if isinstance(after, Line) else after
        wp = wp_best if is_best else win_probability(score.flipped(), cfg.winprob)
        item["class"] = classify_move(
            played_is_best=is_best, wp_best=wp_best, wp_played=wp, cfg=cfg.classification
        )
        item["wp_drop"] = round(max(0.0, wp_best - wp), 1)
        if first_bad is None and item["class"] in BAD_CLASSES:
            better = line_json(boards[k], before.pv, before.score, ctx, max_plies=cfg.tools.line_max_plies)
            first_bad = {
                "ply": k + 1,
                "number": _number(boards[k]),
                **{key: item[key] for key in ("san", "class", "wp_drop")},
                "better": better["san"],
            }
    last, board = evals[-1], boards[-1]
    score = last.score if isinstance(last, Line) else last
    white = score if board.turn == chess.WHITE else score.flipped()
    # Mate(0) không có dấu nên xác suất thắng tính từ bên đi rồi mới đổi sang Trắng.
    wp_turn = win_probability(score, cfg.winprob)
    final: dict[str, Any] = {
        "pov": "white",
        "cp": white.cp,
        "mate": white.mate,
        "wp": round(wp_turn if board.turn == chess.WHITE else 100 - wp_turn, 1),
    }
    if isinstance(last, Line):
        best = line_json(board, last.pv, last.score, ctx, max_plies=cfg.tools.line_max_plies)
        final.update(best_line=best["san"], depth=last.depth)
    else:
        final["game_over"] = board.result()
    return {"final_eval": final, "first_bad": first_bad}


async def verify_line(ctx: AppContext, p: VerifyLine) -> dict[str, Any]:
    board = parse_fen(p.fen) if p.fen else chess.Board()
    boards = [board.copy(stack=False)]
    moves: list[chess.Move] = []
    items: list[dict[str, Any]] = []
    out: dict[str, Any] = {"legal": True}
    for ply, text in enumerate(p.moves, start=1):
        try:
            move = parse_move(board, _MOVE_NUMBER.sub("", text))
        except AppError as exc:
            out = {"legal": False, "illegal": {"ply": ply, "number": _number(board), "move": text,
                                               **(exc.details or {})}}  # fmt: skip
            break
        items.append({"ply": ply, "san": board.san(move)})
        moves.append(move)
        board.push(move)
        boards.append(board.copy(stack=False))
    out["final_fen"] = board.fen()
    if not moves:
        return out
    out["opening"] = _openings(ctx, boards)
    try:
        out.update(_judge(ctx, boards, moves, items, await _evaluate(ctx, boards)))
    except AppError as exc:
        out["engine"] = {"error": {"code": exc.code, "message": exc.message}}
    out["popularity"] = await _popularity(ctx, boards, items)
    out["moves"] = items
    return out
