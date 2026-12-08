"""Bảng phân tích trực tiếp (Stockfish A): top N biến, cập nhật liên tục khi độ sâu tăng.

Mỗi yêu cầu mới hủy phân tích đang chạy; ẩn bảng (``stop``) thì dừng hẳn để tiết kiệm CPU.
Điểm gửi cho UI tính từ góc nhìn bên Trắng (thuận cho thanh đánh giá).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Any

import chess
import chess.engine

from backend.engine.analysis import MAX_PV_PLIES

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class LiveLine:
    rank: int
    cp: int | None  # góc nhìn Trắng
    mate: int | None
    pv_uci: list[str]
    pv_san: list[str]


@dataclass(frozen=True)
class LiveUpdate:
    fen: str
    depth: int
    lines: list[LiveLine]

    def to_json(self) -> dict[str, Any]:
        return {
            "type": "lines",
            "fen": self.fen,
            "depth": self.depth,
            "lines": [vars(line) for line in self.lines],
        }


def snapshot(board: chess.Board, infos: list[chess.engine.InfoDict]) -> LiveUpdate | None:
    """Chuyển trạng thái MultiPV hiện tại thành bản cập nhật; None nếu chưa có biến nào."""
    lines: list[LiveLine] = []
    depth = 0
    for rank, info in enumerate(infos, start=1):
        pov = info.get("score")
        pv = info.get("pv")
        if pov is None or not pv:
            continue
        white = pov.white()
        b = board.copy(stack=False)
        san: list[str] = []
        uci: list[str] = []
        for mv in pv[:MAX_PV_PLIES]:
            if not b.is_legal(mv):
                break
            san.append(b.san(mv))
            uci.append(mv.uci())
            b.push(mv)
        lines.append(LiveLine(rank, white.score(), white.mate(), uci, san))
        depth = max(depth, int(info.get("depth", 0)))
    if not lines:
        return None
    return LiveUpdate(board.fen(), depth, lines)


class LiveAnalyzer:
    """Bọc một tiến trình UCI (python-chess ``Protocol``) dành riêng cho phân tích trực tiếp."""

    def __init__(self, get_engine: Callable[[], Any], *, max_updates_per_sec: int) -> None:
        self._get_engine = get_engine
        self._min_interval = 1.0 / max(1, max_updates_per_sec)

    async def stream(self, board: chess.Board, multipv: int) -> AsyncIterator[LiveUpdate]:
        """Phân tích không giới hạn cho tới khi bên gọi dừng lặp (hủy task)."""
        if board.is_game_over():
            return
        engine = await self._get_engine()
        last_emit = 0.0
        last_depth = -1
        analysis = await engine.analysis(board, multipv=multipv)
        try:
            async for _info in analysis:
                now = time.monotonic()
                infos = [i for i in analysis.multipv if i]
                update = snapshot(board, infos)
                if update is None or (update.depth == last_depth and now - last_emit < 1.0):
                    continue
                if now - last_emit < self._min_interval:
                    continue
                last_emit, last_depth = now, update.depth
                yield update
        finally:
            analysis.stop()
            try:
                await asyncio.wait_for(analysis.wait(), timeout=5)
            except TimeoutError, chess.engine.EngineError, chess.engine.EngineTerminatedError:
                log.warning("live_analysis_stop_failed")
