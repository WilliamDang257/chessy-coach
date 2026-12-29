"""Tablebase tại chỗ (file Syzygy WDL 3–5 quân) cho lúc kiểm bài, không tốn lượt gọi Lichess.

Thế cờ 6–7 quân, hoặc khi cần nước đi tối ưu (``best``), vẫn hỏi Lichess:
giãn cách ``PACE_S`` và chờ khi bị giới hạn.
Tải file: https://tablebase.lichess.ovh/tables/standard/3-4-5-wdl/
"""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

import chess
import chess.syzygy
import httpx

from backend.core.config import TablebaseConfig
from backend.endgame.tablebase import Result, Tablebase, TablebaseUnavailable, TbEntry, TbMove, cache_key

LOCAL_PIECES = 5
PACE_S = 0.8
RETRY_S = 65.0
ORDER: dict[Result, int] = {"win": 0, "draw": 1, "loss": 2}


class LocalTablebase(Tablebase):
    def __init__(
        self, conn: sqlite3.Connection, http: httpx.AsyncClient, cfg: TablebaseConfig, directory: Path
    ) -> None:
        super().__init__(conn, http, cfg)
        found = directory.is_dir() and any(directory.glob("*.rtbw"))
        self._local = chess.syzygy.open_tablebase(str(directory)) if found else None
        self._turn = asyncio.Lock()

    async def best(self, board: chess.Board) -> TbEntry:
        """Từ Lichess: nước xếp từ tốt nhất (tính cả khoảng cách tới thắng)."""
        async with self._turn:
            for wait in (RETRY_S, RETRY_S, None):
                if self.is_cached(board):
                    return await super().probe(board)
                await asyncio.sleep(PACE_S)
                try:
                    return await super().probe(board)
                except TablebaseUnavailable:
                    if wait is None:
                        raise
                    await asyncio.sleep(wait)
        raise AssertionError

    def is_cached(self, board: chess.Board) -> bool:
        sql = "SELECT 1 FROM tablebase_cache WHERE fen = ?"
        return self._conn.execute(sql, (cache_key(board),)).fetchone() is not None

    async def probe(self, board: chess.Board) -> TbEntry:
        if self._local is None or chess.popcount(board.occupied) > LOCAL_PIECES or board.castling_rights:
            return await self.best(board)
        moves = []
        after = board.copy(stack=False)
        for move in board.legal_moves:
            after.push(move)
            moves.append(TbMove(move.uci(), self._result(after, flip=True)))
            after.pop()
        moves.sort(key=lambda m: ORDER[m.result])
        return TbEntry(self._result(board), tuple(moves))

    def _result(self, board: chess.Board, *, flip: bool = False) -> Result:
        assert self._local is not None
        wdl = -2 if board.is_checkmate() else 0 if board.is_stalemate() else self._local.probe_wdl(board)
        if flip:
            wdl = -wdl
        return "win" if wdl == 2 else "loss" if wdl == -2 else "draw"  # ±1: luật 50 nước, tính là hòa
