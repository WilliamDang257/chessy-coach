"""M8: điều phối đồng bộ theo nền tảng, chạy như job ``sync`` (một job mỗi nền tảng)."""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import Any

from backend.core.events import EventBus
from backend.core.jobs import JobQueue
from backend.db.database import utcnow
from backend.sync.service import store_games
from backend.sync.sources import FetchResult, GameSource, RatingPoint, SyncCursor

log = logging.getLogger(__name__)

SYNC_JOB = "sync"
SYNC_PRIORITY = 2


class NotConfigured(LookupError):
    pass


@dataclass(frozen=True)
class SyncSummary:
    platform: str
    added: int
    updated: int
    skipped: int
    last_end_time: str | None


class SyncService:
    def __init__(
        self, conn: sqlite3.Connection, bus: EventBus, queue: JobQueue, sources: dict[str, GameSource]
    ) -> None:
        self._conn = conn
        self._bus = bus
        self._queue = queue
        self._sources = sources
        self._progress: dict[str, dict[str, Any]] = {}  # nền tảng đang đồng bộ -> tiến độ (cho UI)

    def register(self, handlers: dict[str, Any]) -> None:
        handlers[SYNC_JOB] = self.handle_job

    # --- cấu hình -----------------------------------------------------------------------

    def set_username(self, platform: str, username: str) -> None:
        """Đặt username; đổi username thì xóa mốc đồng bộ để tải lại từ đầu (ván cũ vẫn giữ)."""
        username = username.strip()
        row = self._conn.execute("SELECT username FROM sync_state WHERE platform = ?", (platform,)).fetchone()
        if row is not None and row["username"].lower() == username.lower():
            return
        self._conn.execute("BEGIN")
        try:
            self._conn.execute("DELETE FROM sync_state WHERE platform = ?", (platform,))
            if platform == "chesscom":
                self._conn.execute("DELETE FROM sync_archive")
            if username:
                self._conn.execute(
                    "INSERT INTO sync_state (platform, username) VALUES (?, ?)", (platform, username)
                )
            self._conn.execute("COMMIT")
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise

    def configured_platforms(self) -> list[str]:
        return [
            r["platform"] for r in self._conn.execute("SELECT platform FROM sync_state ORDER BY platform")
        ]

    def usernames(self) -> list[str]:
        return [r["username"] for r in self._conn.execute("SELECT username FROM sync_state")]

    # --- job ---------------------------------------------------------------------------

    def enqueue(self, platform: str) -> int | None:
        return self._queue.enqueue(
            SYNC_JOB, {"platform": platform}, dedupe_key=f"sync:{platform}", priority=SYNC_PRIORITY
        )

    def enqueue_all(self) -> list[int]:
        return [j for p in self.configured_platforms() if (j := self.enqueue(p)) is not None]

    async def handle_job(self, payload: dict[str, Any]) -> None:
        await self.sync(str(payload["platform"]))

    async def sync(self, platform: str) -> SyncSummary:
        source = self._sources.get(platform)
        state = self._conn.execute("SELECT * FROM sync_state WHERE platform = ?", (platform,)).fetchone()
        if source is None or state is None:
            raise NotConfigured(f"Chưa cấu hình đồng bộ cho {platform}")
        etags = {r["month"]: r["etag"] for r in self._conn.execute("SELECT month, etag FROM sync_archive")}
        cursor = SyncCursor(
            state["username"], state["last_end_time"], etags if platform == "chesscom" else {}
        )
        progress: dict[str, Any] = {"platform": platform, "done": 0, "total": None, "added": 0}
        self._progress[platform] = progress
        added = updated = 0

        async def on_batch(chunk: FetchResult) -> None:
            # Ghi ngay từng phần: ván hiện dần trên UI, và lỗi giữa chừng không mất phần đã tải.
            nonlocal added, updated
            new, old = await store_games(self._conn, self._bus, chunk.games)
            added, updated = added + len(new), updated + len(old)
            self._save_progress(platform, chunk, finished=False)
            progress.update(done=chunk.progress_done, total=chunk.progress_total, added=added)

        try:
            result = await source.fetch(cursor, on_batch)
            await on_batch(result)  # phần còn lại (Elo hiện tại)
            self._save_progress(platform, result, finished=True)
        except Exception as exc:
            self._conn.execute(
                "UPDATE sync_state SET last_error = ? WHERE platform = ?",
                (f"{type(exc).__name__}: {exc}", platform),
            )
            raise
        finally:
            self._progress.pop(platform, None)
        summary = SyncSummary(platform, added, updated, result.skipped, result.last_end_time)
        log.info(
            "sync_done", extra={"platform": platform, "added": summary.added, "updated": summary.updated}
        )
        await self._bus.publish("sync_finished", {"platform": platform, "added": added})
        return summary

    def progress(self) -> list[dict[str, Any]]:
        """Tiến độ các lần đồng bộ đang chạy: ``done``/``total`` (tháng với Chess.com, ván với Lichess)."""
        return [dict(p) for p in self._progress.values()]

    def _save_progress(self, platform: str, result: FetchResult, *, finished: bool) -> None:
        now = utcnow()
        self._conn.execute("BEGIN")
        try:
            self._upsert_ratings(platform, result.ratings)
            for month, etag in result.archive_etags.items():
                self._conn.execute(
                    "INSERT INTO sync_archive (month, etag, fetched_at) VALUES (?, ?, ?)"
                    " ON CONFLICT (month) DO UPDATE SET etag = excluded.etag,"
                    " fetched_at = excluded.fetched_at",
                    (month, etag, now),
                )
            if result.last_end_time is not None:  # mốc chỉ tiến lên
                self._conn.execute(
                    "UPDATE sync_state SET last_end_time = ? WHERE platform = ?"
                    " AND (last_end_time IS NULL OR last_end_time < ?)",
                    (result.last_end_time, platform, result.last_end_time),
                )
            if finished:
                self._conn.execute(
                    "UPDATE sync_state SET last_success_at = ?, last_error = NULL WHERE platform = ?",
                    (now, platform),
                )
            self._conn.execute("COMMIT")
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise

    def _upsert_ratings(self, platform: str, points: list[RatingPoint]) -> None:
        for p in points:
            self._conn.execute(
                "INSERT INTO rating_history (platform, time_class, date, rating) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (platform, time_class, date) DO UPDATE SET rating = excluded.rating",
                (platform, p.time_class, p.date, p.rating),
            )
