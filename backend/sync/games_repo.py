"""Ghi ván vào ``games`` theo quy tắc upsert và chống trùng (docs/technical-design.md).

- Ván có ID nền tảng: ``UNIQUE (platform, platform_game_id)``; ván cũ chỉ cập nhật kết quả và
  Elo, không ghi đè PGN.
- Ván nhập tay không có ID: ``platform = 'local'`` + ``fingerprint``; trùng thì bỏ qua.
"""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from typing import Literal

from backend.db.database import utcnow

Platform = Literal["chesscom", "lichess", "local"]


@dataclass(frozen=True)
class GameRecord:
    platform: Platform
    platform_game_id: str | None
    source: Literal["sync", "import"]
    pgn: str
    played_at: str
    time_class: str
    color: Literal["white", "black"]
    result: Literal["win", "loss", "draw"]
    termination: str | None
    eco: str | None
    opening_name: str | None
    white_name: str | None
    black_name: str | None
    user_elo: int | None
    opp_elo: int | None
    platform_eval: str | None
    counts_for_metrics: bool
    fingerprint: str | None = None


@dataclass(frozen=True)
class UpsertResult:
    game_id: int
    is_new: bool


def fingerprint(date: str, white: str, black: str, uci_moves: list[str]) -> str:
    raw = "|".join([date, white.lower(), black.lower(), " ".join(uci_moves)])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def upsert_game(conn: sqlite3.Connection, g: GameRecord) -> UpsertResult:
    """Thêm ván mới hoặc cập nhật kết quả/Elo của ván đã có. Không tự mở transaction."""
    if g.platform != "local" and not g.platform_game_id:
        raise ValueError("Ván Chess.com/Lichess cần platform_game_id")
    if g.platform == "local" and not g.fingerprint:
        raise ValueError("Ván nhập tay không có ID cần fingerprint")

    if g.platform == "local":
        existing = conn.execute("SELECT id FROM games WHERE fingerprint = ?", (g.fingerprint,)).fetchone()
        if existing is not None:
            return UpsertResult(existing["id"], is_new=False)
    else:
        existing = conn.execute(
            "SELECT id FROM games WHERE platform = ? AND platform_game_id = ?",
            (g.platform, g.platform_game_id),
        ).fetchone()
        if existing is not None:
            conn.execute(
                "UPDATE games SET result = ?, user_elo = ?, opp_elo = ? WHERE id = ?",
                (g.result, g.user_elo, g.opp_elo, existing["id"]),
            )
            return UpsertResult(existing["id"], is_new=False)

    cur = conn.execute(
        """
        INSERT INTO games (platform, platform_game_id, source, fingerprint, pgn, played_at, time_class,
                           color, result, termination, eco, opening_name, white_name, black_name,
                           user_elo, opp_elo, platform_eval, counts_for_metrics, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            g.platform,
            g.platform_game_id,
            g.source,
            g.fingerprint,
            g.pgn,
            g.played_at,
            g.time_class,
            g.color,
            g.result,
            g.termination,
            g.eco,
            g.opening_name,
            g.white_name,
            g.black_name,
            g.user_elo,
            g.opp_elo,
            g.platform_eval,
            int(g.counts_for_metrics),
            utcnow(),
        ),
    )
    assert cur.lastrowid is not None
    return UpsertResult(cur.lastrowid, is_new=True)
