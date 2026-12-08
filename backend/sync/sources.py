"""Giao diện chung cho nguồn ván (M8): adapter Chess.com và Lichess."""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

import chess.pgn

from backend.sync.games_repo import GameRecord


@dataclass(frozen=True)
class RatingPoint:
    time_class: str
    date: str  # YYYY-MM-DD
    rating: int


@dataclass
class FetchResult:
    games: list[GameRecord] = field(default_factory=list)
    ratings: list[RatingPoint] = field(default_factory=list)
    last_end_time: str | None = None  # thời điểm kết thúc ván mới nhất đã thấy (ISO UTC)
    archive_etags: dict[str, str] = field(default_factory=dict)  # chỉ Chess.com: YYYY-MM -> ETag
    skipped: int = 0  # ván bỏ qua (biến thể, chưa kết thúc...)


@dataclass(frozen=True)
class SyncCursor:
    username: str
    last_end_time: str | None
    archive_etags: dict[str, str]


class GameSource(Protocol):
    platform: str

    async def fetch(self, cursor: SyncCursor) -> FetchResult: ...


def iso_from_epoch(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def epoch_from_iso(value: str) -> float:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def count_full_moves(pgn: str) -> int:
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None:
        return 0
    plies = sum(1 for _ in game.mainline_moves())
    return (plies + 1) // 2


def pgn_headers(pgn: str) -> chess.pgn.Headers:
    headers = chess.pgn.read_headers(io.StringIO(pgn))
    return headers if headers is not None else chess.pgn.Headers()


def played_at_from_headers(headers: chess.pgn.Headers, fallback: str) -> str:
    date = headers.get("UTCDate") or ""
    time = headers.get("UTCTime") or ""
    if date and time and "?" not in date:
        return f"{date.replace('.', '-')}T{time}Z"
    return fallback
