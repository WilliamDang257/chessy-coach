"""``WS /api/analysis/stream``: bảng phân tích top N, cập nhật liên tục.

client → server: ``{"type": "analyze", "fen": "...", "multipv": 3}`` hoặc ``{"type": "stop"}``
server → client: ``{"type": "lines", "fen", "depth", "lines": [{rank, cp, mate, pv_uci, pv_san}]}``
(điểm theo góc nhìn Trắng), ``{"type": "game_over", "fen", "result", "reason"}`` khi thế cờ đã
kết thúc, ``{"type": "error", "code", "message"}``.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

import chess
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.api.common import websocket_authorized
from backend.context import AppContext
from backend.engine.stockfish import EngineUnavailable

log = logging.getLogger(__name__)
router = APIRouter()
MAX_MULTIPV = 5


async def _pump(ws: WebSocket, ctx: AppContext, board: chess.Board, multipv: int) -> None:
    outcome = board.outcome()
    if outcome is not None:  # thế cờ đã kết thúc: không cần engine, báo ngay để UI không chờ
        await ws.send_json(
            {
                "type": "game_over",
                "fen": board.fen(),
                "result": outcome.result(),
                "reason": outcome.termination.name.lower(),
            }
        )
        return
    try:
        async for update in ctx.live.stream(board, multipv):
            await ws.send_json(update.to_json())
    except (EngineUnavailable, OSError) as exc:
        await ws.send_json({"type": "error", "code": "engine_unavailable", "message": str(exc)})


async def _cancel(task: asyncio.Task[None] | None) -> None:
    if task is not None and not task.done():
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


@router.websocket("/api/analysis/stream")
async def analysis_stream(ws: WebSocket) -> None:
    if not websocket_authorized(ws):
        await ws.close(code=4401)  # trước accept: uvicorn từ chối bắt tay bằng HTTP 403
        return
    ctx: AppContext = ws.app.state.ctx
    await ws.accept()
    task: asyncio.Task[None] | None = None
    try:
        while True:
            msg: dict[str, Any] = await ws.receive_json()
            kind = msg.get("type")
            if kind == "stop":
                await _cancel(task)
                task = None
                continue
            if kind != "analyze":
                await ws.send_json(
                    {"type": "error", "code": "bad_message", "message": "type phải là analyze/stop"}
                )
                continue
            try:
                board = chess.Board(str(msg.get("fen", "")))
            except ValueError as exc:
                await ws.send_json({"type": "error", "code": "invalid_fen", "message": str(exc)})
                continue
            default_pv = ctx.cfg.engine.live_multipv
            multipv = max(1, min(int(msg.get("multipv", default_pv)), MAX_MULTIPV))
            await _cancel(task)  # thế cờ mới: hủy phân tích cũ
            task = asyncio.create_task(_pump(ws, ctx, board, multipv))
    except WebSocketDisconnect:
        pass
    finally:
        await _cancel(task)
