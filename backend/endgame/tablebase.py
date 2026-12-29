"""Client Lichess Tablebase (Syzygy, tối đa 7 quân): kết quả chính xác, cache trong ``tablebase_cache``.

Chỉ gửi FEN. API trả ``category`` của thế cờ theo góc nhìn bên phải đi, còn ``category`` của từng nước theo
góc nhìn đối phương sau nước đó, tốt nhất đứng trước. ``cursed-win``/``blessed-loss`` là hòa (luật 50 nước).
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from dataclasses import dataclass
from typing import Literal

import chess
import httpx

from backend.core.config import TablebaseConfig
from backend.db.database import utcnow

log = logging.getLogger(__name__)

Result = Literal["win", "draw", "loss"]
RANK: dict[Result, int] = {"loss": 0, "draw": 1, "win": 2}
_RESULT: dict[str, Result] = {
    "win": "win",
    "loss": "loss",
    "draw": "draw",
    "cursed-win": "draw",
    "blessed-loss": "draw",
}
_FLIP: dict[Result, Result] = {"win": "loss", "draw": "draw", "loss": "win"}


class TablebaseUnavailable(Exception):
    """Không có kết quả chắc chắn: mất mạng, bị giới hạn, quá nhiều quân hoặc kết quả không rõ."""


@dataclass(frozen=True)
class TbMove:
    uci: str
    result: Result  # theo góc nhìn bên vừa đi


@dataclass(frozen=True)
class TbEntry:
    result: Result  # theo góc nhìn bên phải đi
    moves: tuple[TbMove, ...]  # tốt nhất trước

    def keeping(self) -> list[str]:
        """Các nước giữ được kết quả của thế cờ."""
        return [m.uci for m in self.moves if m.result == self.result]


def cache_key(board: chess.Board) -> str:
    return f"{board.epd()} 0 1"


def parse(body: dict[str, object]) -> TbEntry:
    raw = body.get("moves")
    category = _RESULT.get(str(body.get("category")))
    if category is None or not isinstance(raw, list):
        raise TablebaseUnavailable(f"category={body.get('category')}")
    moves = []
    for m in raw:
        after = _RESULT.get(str(m.get("category")))
        if after is None:
            raise TablebaseUnavailable(f"category={m.get('category')}")
        moves.append(TbMove(str(m["uci"]), _FLIP[after]))
    return TbEntry(category, tuple(moves))


class Tablebase:
    def __init__(
        self,
        conn: sqlite3.Connection,
        http: httpx.AsyncClient,
        cfg: TablebaseConfig,
    ) -> None:
        self._conn = conn
        self._http = http
        self._cfg = cfg
        self._blocked_until = 0.0

    def supports(self, board: chess.Board) -> bool:
        return chess.popcount(board.occupied) <= self._cfg.max_pieces and not board.castling_rights

    async def probe(self, board: chess.Board) -> TbEntry:
        if not self.supports(board):
            raise TablebaseUnavailable("too_many_pieces")
        key = cache_key(board)
        row = self._conn.execute("SELECT body FROM tablebase_cache WHERE fen = ?", (key,)).fetchone()
        if row is not None:
            data = json.loads(row["body"])
            return TbEntry(data["result"], tuple(TbMove(u, r) for u, r in data["moves"]))
        if time.monotonic() < self._blocked_until:
            raise TablebaseUnavailable("rate_limited")
        try:
            resp = await self._http.get(
                self._cfg.url,
                params={"fen": key},
                timeout=self._cfg.timeout_s,
            )
        except httpx.HTTPError as exc:
            log.warning("tablebase_unreachable", extra={"error": type(exc).__name__})
            raise TablebaseUnavailable("network") from exc
        if resp.status_code == 429:
            self._blocked_until = time.monotonic() + self._cfg.backoff_s
        if resp.status_code != 200:
            log.warning("tablebase_error", extra={"status": resp.status_code})
            raise TablebaseUnavailable(f"http_{resp.status_code}")
        try:
            entry = parse(resp.json())
        except (ValueError, KeyError, AttributeError) as exc:
            raise TablebaseUnavailable("bad_response") from exc
        body = json.dumps({"result": entry.result, "moves": [[m.uci, m.result] for m in entry.moves]})
        self._conn.execute(
            "INSERT INTO tablebase_cache (fen, body, fetched_at) VALUES (?, ?, ?)"
            " ON CONFLICT (fen) DO UPDATE SET body = excluded.body, fetched_at = excluded.fetched_at",
            (key, body, utcnow()),
        )
        return entry
