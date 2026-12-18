"""Client Lichess Opening Explorer (thống kê nước theo dải Elo), cache trong ``explorer_cache``.

Cần token cá nhân của Lichess (lưu trong Credential Manager); không bao giờ ghi token vào log.
Mỗi thế cờ chỉ gọi mạng một lần trong ``explorer.cache_days`` ngày.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from backend.core.config import AppConfig
from backend.core.errors import AppError
from backend.db.database import utcnow

log = logging.getLogger(__name__)

RATING_BUCKETS = (0, 1000, 1200, 1400, 1600, 1800, 2000, 2200, 2500)


def rating_buckets(elo_band: str | None) -> list[int]:
    """Nhóm rating của Explorer nằm trong dải "1400-1600"; không có dải thì lấy mọi nhóm."""
    if not elo_band:
        return list(RATING_BUCKETS)
    try:
        low, high = (int(x) for x in elo_band.split("-", 1))
    except ValueError as exc:
        raise AppError("invalid_elo_band", "elo_band phải có dạng 1400-1600") from exc
    picked = [b for b in RATING_BUCKETS if low <= b < high]
    if not picked:  # dải hẹp nằm gọn trong một nhóm
        picked = [max(b for b in RATING_BUCKETS if b <= low)]
    return picked


def _summary(body: dict[str, Any], top: int) -> dict[str, Any]:
    total = body.get("white", 0) + body.get("draws", 0) + body.get("black", 0)
    moves = []
    for m in body.get("moves", [])[:top]:
        n = m.get("white", 0) + m.get("draws", 0) + m.get("black", 0)
        if not n:
            continue
        moves.append(
            {
                "san": m["san"],
                "games": n,
                "white": round(m["white"] / n, 2),
                "draw": round(m["draws"] / n, 2),
                "black": round(m["black"] / n, 2),
            }
        )
    out: dict[str, Any] = {"games": total, "moves": moves}
    if total:
        out.update(
            white=round(body["white"] / total, 2),
            draw=round(body["draws"] / total, 2),
            black=round(body["black"] / total, 2),
        )
    return out


async def explorer_stats(
    conn: sqlite3.Connection,
    http: httpx.AsyncClient,
    cfg: AppConfig,
    *,
    token: str | None,
    fen: str,
    elo_band: str | None,
) -> dict[str, Any]:
    ratings = rating_buckets(elo_band)
    e = cfg.explorer
    key = f"lichess|{fen}|{','.join(map(str, ratings))}|{','.join(e.speeds)}"
    row = conn.execute("SELECT body, fetched_at FROM explorer_cache WHERE key = ?", (key,)).fetchone()
    if row and datetime.fromisoformat(row["fetched_at"]) > datetime.now(UTC) - timedelta(days=e.cache_days):
        cached: dict[str, Any] = json.loads(row["body"])
        return cached
    if not token:
        raise AppError(
            "needs_lichess_token", "Thống kê Explorer cần token Lichess: thêm trong Cài đặt của app"
        )
    params = {
        "fen": fen,
        "ratings": ",".join(map(str, ratings)),
        "speeds": ",".join(e.speeds),
        "moves": str(e.top_moves),
        "topGames": "0",
        "recentGames": "0",
    }
    try:
        resp = await http.get(
            e.url, params=params, headers={"Authorization": f"Bearer {token}"}, timeout=e.timeout_s
        )
    except httpx.HTTPError as exc:
        log.warning("explorer_unreachable", extra={"error": type(exc).__name__})
        raise AppError("explorer_unavailable", "Không gọi được Lichess Explorer; thử lại sau") from exc
    if resp.status_code in (401, 403):
        raise AppError("needs_lichess_token", "Token Lichess bị từ chối: kiểm tra lại trong Cài đặt")
    if resp.status_code != 200:
        raise AppError("explorer_unavailable", f"Lichess Explorer trả mã {resp.status_code}")
    summary = {"source": "lichess", "rating_band": elo_band or "all", **_summary(resp.json(), e.top_moves)}
    conn.execute(
        "INSERT INTO explorer_cache (key, body, fetched_at) VALUES (?, ?, ?)"
        " ON CONFLICT (key) DO UPDATE SET body = excluded.body, fetched_at = excluded.fetched_at",
        (key, json.dumps(summary, ensure_ascii=False), utcnow()),
    )
    return summary
