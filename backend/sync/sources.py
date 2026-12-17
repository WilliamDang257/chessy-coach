"""Giao diện chung cho nguồn ván (M8): adapter Chess.com và Lichess."""

from __future__ import annotations

import io
from collections.abc import Awaitable, Callable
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
    progress_done: int = 0  # Chess.com: số tháng đã xử lý; Lichess: số ván đã đọc
    progress_total: int | None = None  # Chess.com: số tháng cần xử lý; Lichess: không biết trước

    def note_end_time(self, end_iso: str) -> None:
        if self.last_end_time is None or end_iso > self.last_end_time:
            self.last_end_time = end_iso

    def absorb(self, chunk: FetchResult) -> None:
        """Gộp một phần vào kết quả tổng (khi không ghi theo từng phần)."""
        self.games.extend(chunk.games)
        self.ratings.extend(chunk.ratings)
        self.archive_etags.update(chunk.archive_etags)
        self.skipped += chunk.skipped
        if chunk.last_end_time is not None:
            self.note_end_time(chunk.last_end_time)
        self.progress_done, self.progress_total = chunk.progress_done, chunk.progress_total


OnBatch = Callable[[FetchResult], Awaitable[None]]


async def emit(out: FetchResult, chunk: FetchResult, on_batch: OnBatch | None) -> None:
    """Giao một phần cho ``on_batch`` (để ghi ngay và báo tiến độ), hoặc gộp vào ``out`` nếu không có."""
    if on_batch is None:
        out.absorb(chunk)
        return
    await on_batch(chunk)
    out.skipped += chunk.skipped
    if chunk.last_end_time is not None:
        out.note_end_time(chunk.last_end_time)
    out.progress_done, out.progress_total = chunk.progress_done, chunk.progress_total


@dataclass(frozen=True)
class SyncCursor:
    username: str
    last_end_time: str | None
    archive_etags: dict[str, str]


class GameSource(Protocol):
    platform: str

    async def fetch(self, cursor: SyncCursor, on_batch: OnBatch | None = None) -> FetchResult:
        """Tải ván mới. Có ``on_batch``: giao từng phần (mỗi tháng / mỗi lô ván) ngay khi có, kết quả trả
        về chỉ còn phần chưa giao (ví dụ Elo hiện tại)."""
        ...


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
