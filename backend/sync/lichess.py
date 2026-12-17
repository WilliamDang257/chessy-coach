"""Adapter Lichess API.

- ``GET /api/games/user/{user}?since=...&clocks=true&evals=true&opening=true&pgnInJson=true``
  trả ndjson, đọc từng dòng (stream).
- ``GET /api/user/{user}/rating-history`` → lịch sử Elo (tháng đánh số từ 0).
- Token cá nhân không bắt buộc; có token thì tải nhanh hơn.
"""

from __future__ import annotations

import json
import logging
from datetime import date
from typing import Any, Literal

import httpx

from backend.core.config import AppConfig
from backend.goals.metrics import counts_for_metrics
from backend.sync.games_repo import GameRecord
from backend.sync.http import ApiError, Sleep, get_with_retry
from backend.sync.sources import (
    FetchResult,
    OnBatch,
    RatingPoint,
    SyncCursor,
    count_full_moves,
    emit,
    epoch_from_iso,
    iso_from_epoch,
)

log = logging.getLogger(__name__)

BASE = "https://lichess.org"
BATCH_SIZE = 200  # ghi và báo tiến độ sau mỗi lô ván
SKIP_STATUS = frozenset({"aborted", "noStart", "created", "started"})
TERMINATION = {
    "mate": "checkmate",
    "resign": "resign",
    "outoftime": "timeout",
    "timeout": "abandoned",  # Lichess: đối thủ rời ván
    "stalemate": "stalemate",
    "draw": "draw",
    "cheat": "cheat",
}
SPEED = {"ultraBullet": "ultrabullet", "correspondence": "daily"}
PERF_NAMES = {
    "Bullet": "bullet",
    "Blitz": "blitz",
    "Rapid": "rapid",
    "Classical": "classical",
    "Correspondence": "daily",
    "UltraBullet": "ultrabullet",
}


def parse_game(raw: dict[str, Any], username: str, cfg: AppConfig) -> GameRecord | None:
    if raw.get("variant") != "standard" or raw.get("status") in SKIP_STATUS or not raw.get("pgn"):
        return None
    if raw.get("initialFen"):
        return None
    players = raw.get("players", {})
    white, black = players.get("white", {}), players.get("black", {})
    uname = username.lower()
    if str(white.get("user", {}).get("id", "")).lower() == uname:
        color: Literal["white", "black"] = "white"
        user, opp = white, black
    elif str(black.get("user", {}).get("id", "")).lower() == uname:
        color, user, opp = "black", black, white
    else:
        return None
    winner = raw.get("winner")
    result: Literal["win", "loss", "draw"] = (
        "draw" if winner is None else ("win" if winner == color else "loss")
    )
    speed = str(raw.get("speed", "unknown"))
    time_class = SPEED.get(speed, speed)
    opening = raw.get("opening") or {}
    analysis = {c: p.get("analysis") for c, p in (("white", white), ("black", black)) if p.get("analysis")}
    pgn: str = raw["pgn"]
    return GameRecord(
        platform="lichess",
        platform_game_id=str(raw["id"]),
        source="sync",
        pgn=pgn,
        played_at=iso_from_epoch(raw.get("createdAt", 0) / 1000),
        time_class=time_class,
        color=color,
        result=result,
        termination=TERMINATION.get(str(raw.get("status")), raw.get("status")),
        eco=opening.get("eco"),
        opening_name=opening.get("name"),
        white_name=white.get("user", {}).get("name"),
        black_name=black.get("user", {}).get("name"),
        user_elo=user.get("rating"),
        opp_elo=opp.get("rating"),
        platform_eval=json.dumps(analysis) if analysis else None,
        counts_for_metrics=counts_for_metrics(time_class, count_full_moves(pgn), cfg.metrics),
    )


def parse_rating_history(data: list[dict[str, Any]]) -> list[RatingPoint]:
    out: list[RatingPoint] = []
    for perf in data:
        time_class = PERF_NAMES.get(str(perf.get("name")))
        if time_class is None:
            continue
        for year, month0, day, rating in perf.get("points", []):
            out.append(RatingPoint(time_class, date(year, month0 + 1, day).isoformat(), int(rating)))
    return out


class LichessSource:
    platform = "lichess"

    def __init__(
        self,
        client: httpx.AsyncClient,
        cfg: AppConfig,
        *,
        token: str | None = None,
        sleep: Sleep | None = None,
    ) -> None:
        self._client = client
        self._cfg = cfg
        self._sleep = sleep
        self._headers = {"User-Agent": cfg.sync.user_agent}
        self.set_token(token)

    def set_token(self, token: str | None) -> None:
        """Đổi token khi người dùng cập nhật trong Cài đặt."""
        if token:
            self._headers["Authorization"] = f"Bearer {token}"
        else:
            self._headers.pop("Authorization", None)

    async def fetch(self, cursor: SyncCursor, on_batch: OnBatch | None = None) -> FetchResult:
        user = cursor.username.lower()
        out = FetchResult(last_end_time=cursor.last_end_time)
        params = {
            "clocks": "true",
            "evals": "true",
            "opening": "true",
            "pgnInJson": "true",
            "sort": "dateAsc",
        }
        if cursor.last_end_time:
            params["since"] = str(int(epoch_from_iso(cursor.last_end_time) * 1000) + 1)
        headers = {**self._headers, "Accept": "application/x-ndjson"}
        async with self._client.stream(
            "GET", f"{BASE}/api/games/user/{user}", params=params, headers=headers
        ) as resp:
            if resp.status_code != 200:
                raise ApiError(f"Lichess trả HTTP {resp.status_code}", resp.status_code)
            seen = 0
            chunk = FetchResult()
            async for line in resp.aiter_lines():
                if not line.strip():
                    continue
                raw = json.loads(line)
                seen += 1
                record = parse_game(raw, cursor.username, self._cfg)
                if record is None:
                    chunk.skipped += 1
                else:
                    chunk.games.append(record)
                    chunk.note_end_time(iso_from_epoch(raw.get("lastMoveAt", raw.get("createdAt", 0)) / 1000))
                if seen % BATCH_SIZE == 0:
                    chunk.progress_done = seen
                    await emit(out, chunk, on_batch)
                    chunk = FetchResult()
            chunk.progress_done = seen
            await emit(out, chunk, on_batch)

        kwargs: dict[str, Any] = {"delays": self._cfg.sync.retry_delays_s, "headers": self._headers}
        if self._sleep is not None:
            kwargs["sleep"] = self._sleep
        hist = await get_with_retry(self._client, f"{BASE}/api/user/{user}/rating-history", **kwargs)
        out.ratings.extend(parse_rating_history(hist.json()))
        return out
