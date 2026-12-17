"""Adapter Chess.com Published-Data API (không cần key).

1. ``GET /pub/player/{user}/games/archives`` → URL theo tháng.
2. Chỉ tải các tháng từ tháng của ``last_end_time``; gửi ``If-None-Match``, 304 thì bỏ qua.
3. ``platform_game_id`` = ID số trong URL ván (trùng với tag ``[Link]`` của PGN tải về, để
   chống trùng với ván nhập tay).
4. ``GET /pub/player/{user}/stats`` → Elo hiện tại; lịch sử Elo dựng thêm từ Elo trong từng ván.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any, Literal

import httpx

from backend.core.config import AppConfig
from backend.goals.metrics import counts_for_metrics
from backend.sync.games_repo import GameRecord
from backend.sync.http import Sleep, get_with_retry
from backend.sync.sources import (
    FetchResult,
    OnBatch,
    RatingPoint,
    SyncCursor,
    count_full_moves,
    emit,
    epoch_from_iso,
    iso_from_epoch,
    pgn_headers,
    played_at_from_headers,
)

BASE = "https://api.chess.com/pub"
ARCHIVE_MONTH = re.compile(r"/games/(\d{4})/(\d{2})$")
GAME_ID = re.compile(r"/game/(?:live/|daily/)?(\d+)")
DRAW_CODES = frozenset({"agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient"})
LOSS_TERMINATION = {
    "checkmated": "checkmate",
    "timeout": "timeout",
    "resigned": "resign",
    "abandoned": "abandoned",
}
STATS_KEYS = {
    "chess_bullet": "bullet",
    "chess_blitz": "blitz",
    "chess_rapid": "rapid",
    "chess_daily": "daily",
}


def _month_of(iso: str) -> str:
    return iso[:7]


def _result(user: dict[str, Any], opp: dict[str, Any]) -> tuple[Literal["win", "loss", "draw"], str | None]:
    ures, ores = user.get("result", ""), opp.get("result", "")
    if ures == "win":
        return "win", LOSS_TERMINATION.get(ores, ores or None)
    if ures in DRAW_CODES:
        return "draw", "stalemate" if ures == "stalemate" else "draw"
    return "loss", LOSS_TERMINATION.get(ures, ures or None)


def parse_game(raw: dict[str, Any], username: str, cfg: AppConfig) -> GameRecord | None:
    """Chuyển một ván JSON của Chess.com thành ``GameRecord``; None nếu bỏ qua."""
    if raw.get("rules") != "chess" or not raw.get("pgn"):
        return None
    m = GAME_ID.search(raw.get("url", ""))
    if m is None:
        return None
    white, black = raw.get("white", {}), raw.get("black", {})
    uname = username.lower()
    if str(white.get("username", "")).lower() == uname:
        color: Literal["white", "black"] = "white"
        user, opp = white, black
    elif str(black.get("username", "")).lower() == uname:
        color, user, opp = "black", black, white
    else:
        return None
    pgn: str = raw["pgn"]
    headers = pgn_headers(pgn)
    if headers.get("SetUp") == "1":
        return None
    result, termination = _result(user, opp)
    time_class = str(raw.get("time_class", "unknown"))
    end_iso = iso_from_epoch(float(raw.get("end_time", 0)))
    accuracies = raw.get("accuracies")
    return GameRecord(
        platform="chesscom",
        platform_game_id=m.group(1),
        source="sync",
        pgn=pgn,
        played_at=played_at_from_headers(headers, end_iso),
        time_class=time_class,
        color=color,
        result=result,
        termination=termination,
        eco=headers.get("ECO") or None,
        opening_name=None,
        white_name=white.get("username"),
        black_name=black.get("username"),
        user_elo=user.get("rating"),
        opp_elo=opp.get("rating"),
        platform_eval=json.dumps({"accuracies": accuracies}) if accuracies else None,
        counts_for_metrics=counts_for_metrics(time_class, count_full_moves(pgn), cfg.metrics),
    )


class ChessComSource:
    platform = "chesscom"

    def __init__(self, client: httpx.AsyncClient, cfg: AppConfig, *, sleep: Sleep | None = None) -> None:
        self._client = client
        self._cfg = cfg
        self._sleep = sleep
        self._headers = {"User-Agent": cfg.sync.user_agent, "Accept": "application/json"}

    async def _get(self, url: str, extra: dict[str, str] | None = None) -> httpx.Response:
        kwargs: dict[str, Any] = {
            "delays": self._cfg.sync.retry_delays_s,
            "headers": {**self._headers, **(extra or {})},
        }
        if self._sleep is not None:
            kwargs["sleep"] = self._sleep
        return await get_with_retry(self._client, url, **kwargs)

    async def fetch(self, cursor: SyncCursor, on_batch: OnBatch | None = None) -> FetchResult:
        user = cursor.username.lower()
        out = FetchResult(last_end_time=cursor.last_end_time)
        archives = (await self._get(f"{BASE}/player/{user}/games/archives")).json().get("archives", [])
        since_month = _month_of(cursor.last_end_time) if cursor.last_end_time else ""
        since_epoch = epoch_from_iso(cursor.last_end_time) if cursor.last_end_time else 0.0

        todo: list[tuple[str, str]] = []
        for url in archives:  # Chess.com trả theo thứ tự tháng tăng dần
            mm = ARCHIVE_MONTH.search(url)
            if mm is not None and (month := f"{mm.group(1)}-{mm.group(2)}") >= since_month:
                todo.append((month, url))

        for index, (month, url) in enumerate(todo, start=1):
            chunk = FetchResult(progress_done=index, progress_total=len(todo))
            extra = {}
            if etag := cursor.archive_etags.get(month):
                extra["If-None-Match"] = etag
            resp = await self._get(url, extra)
            if resp.status_code != 304:
                for raw in resp.json().get("games", []):
                    end_time = float(raw.get("end_time", 0))
                    if end_time <= since_epoch:
                        continue
                    record = parse_game(raw, cursor.username, self._cfg)
                    if record is None:
                        chunk.skipped += 1
                        continue
                    chunk.games.append(record)
                    end_iso = iso_from_epoch(end_time)
                    chunk.note_end_time(end_iso)
                    if record.user_elo:
                        chunk.ratings.append(RatingPoint(record.time_class, end_iso[:10], record.user_elo))
                if new_etag := resp.headers.get("ETag"):
                    chunk.archive_etags[month] = new_etag
            await emit(out, chunk, on_batch)

        stats = (await self._get(f"{BASE}/player/{user}/stats")).json()
        for key, time_class in STATS_KEYS.items():
            last = stats.get(key, {}).get("last")
            if last and "rating" in last:
                date = datetime.fromtimestamp(float(last.get("date", 0)), UTC).date().isoformat()
                out.ratings.append(RatingPoint(time_class, date, int(last["rating"])))
        return out
