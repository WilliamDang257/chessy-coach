"""Nghiệp vụ đưa ván vào app: ghi DB, phát ``game_synced``, xếp job phân tích."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from typing import Any

from backend.core.config import AppConfig
from backend.core.events import EventBus
from backend.sync.games_repo import GameRecord, upsert_game
from backend.sync.pgn_import import Color, parse_pgn_file


@dataclass
class ImportSummary:
    added: list[int] = field(default_factory=list)
    duplicates: list[int] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)


async def store_games(
    conn: sqlite3.Connection, bus: EventBus, records: list[GameRecord]
) -> tuple[list[int], list[int]]:
    """Ghi từng ván trong transaction riêng; phát ``game_synced`` cho ván mới."""
    added: list[int] = []
    existing: list[int] = []
    for record in records:
        conn.execute("BEGIN")
        try:
            res = upsert_game(conn, record)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        (added if res.is_new else existing).append(res.game_id)
        if res.is_new:
            await bus.publish("game_synced", {"game_id": res.game_id, "source": record.source})
    return added, existing


async def import_pgn(
    conn: sqlite3.Connection,
    bus: EventBus,
    text: str,
    *,
    usernames: list[str],
    color: Color | None,
    cfg: AppConfig,
) -> ImportSummary:
    parsed, errors = parse_pgn_file(text, usernames=usernames, color=color, cfg=cfg)
    added, duplicates = await store_games(conn, bus, [p.record for p in parsed])
    return ImportSummary(
        added=added,
        duplicates=duplicates,
        errors=[{"index": i, "code": e.code, "message": str(e)} for i, e in errors],
    )
