"""Hàng đợi việc nền lưu trong SQLite (bảng ``jobs``) và worker asyncio.

- ``dedupe_key`` + chỉ mục duy nhất trên các job ``queued``/``running``: cùng một việc không
  được xếp hai lần (ví dụ một job ``sync`` mỗi nền tảng, ``analyze:<game_id>:<engine>``).
- Lỗi thì tăng ``attempts`` và hẹn chạy lại; quá ``max_attempts`` thì ``failed``.
- Khi khởi động, job ``running`` dở dang (app tắt giữa chừng) được đưa lại về ``queued``.
- Có thể chạy nhiều worker trên cùng hàng đợi, mỗi worker một làn (``only``/``skip`` theo ``kind``): đồng bộ
  chỉ chờ mạng nên chạy làn riêng, không phải đợi ván đang phân tích xong.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sqlite3
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from backend.db.database import utcnow

log = logging.getLogger(__name__)

Handler = Callable[[dict[str, Any]], Awaitable[None]]


@dataclass(frozen=True)
class Job:
    id: int
    kind: str
    payload: dict[str, Any]
    attempts: int


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")


def _kind_filter(only: Collection[str], skip: Collection[str]) -> tuple[str, list[str]]:
    """Điều kiện SQL thêm vào ``WHERE`` để một worker chỉ thấy các ``kind`` của làn mình."""
    sql, args = "", []
    if only:
        sql += f" AND kind IN ({', '.join('?' * len(only))})"
        args += list(only)
    if skip:
        sql += f" AND kind NOT IN ({', '.join('?' * len(skip))})"
        args += list(skip)
    return sql, args


class JobQueue:
    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        retry_delays_s: Sequence[float] = (1, 2, 4),
        max_attempts: int = 3,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._conn = conn
        self._delays = list(retry_delays_s)
        self._max_attempts = max_attempts
        self._clock = clock or (lambda: datetime.now(UTC))
        self._wakeups: list[asyncio.Event] = []

    def new_wakeup(self) -> asyncio.Event:
        """Sự kiện riêng của một worker, được bật mỗi khi có việc mới xếp vào hàng."""
        event = asyncio.Event()
        self._wakeups.append(event)
        return event

    def enqueue(
        self,
        kind: str,
        payload: dict[str, Any],
        *,
        dedupe_key: str | None = None,
        priority: int = 5,
    ) -> int | None:
        """Xếp việc; trả về id, hoặc None nếu đã có việc cùng ``dedupe_key`` đang chờ/chạy (khi đó việc đang
        chờ được nâng lên ``priority`` nếu ưu tiên hơn, ví dụ người dùng mở một ván đang xếp hàng)."""
        now = utcnow()
        try:
            cur = self._conn.execute(
                "INSERT INTO jobs (kind, payload, dedupe_key, priority, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (kind, json.dumps(payload), dedupe_key, priority, now, now),
            )
        except sqlite3.IntegrityError:
            if dedupe_key is not None:
                self._conn.execute(
                    "UPDATE jobs SET priority = ?, updated_at = ?"
                    " WHERE dedupe_key = ? AND status = 'queued' AND priority > ?",
                    (priority, now, dedupe_key, priority),
                )
            return None
        for event in self._wakeups:
            event.set()
        return cur.lastrowid

    def claim_next(self, *, only: Collection[str] = (), skip: Collection[str] = ()) -> Job | None:
        """Lấy việc ưu tiên cao nhất đã tới hạn (trong các ``kind`` của làn) và đánh dấu ``running``."""
        now = _iso(self._clock())
        kinds, kind_args = _kind_filter(only, skip)
        row = self._conn.execute(
            f"""
            UPDATE jobs SET status = 'running', updated_at = ?
            WHERE id = (
              SELECT id FROM jobs
              WHERE status = 'queued' AND (run_after IS NULL OR run_after <= ?){kinds}
              ORDER BY priority, id LIMIT 1
            )
            RETURNING id, kind, payload, attempts
            """,
            (now, now, *kind_args),
        ).fetchone()
        if row is None:
            return None
        return Job(row["id"], row["kind"], json.loads(row["payload"]), row["attempts"])

    def complete(self, job_id: int) -> None:
        self._conn.execute(
            "UPDATE jobs SET status = 'done', last_error = NULL, updated_at = ? WHERE id = ?",
            (utcnow(), job_id),
        )

    def fail(self, job_id: int, error: str) -> str:
        """Ghi lỗi; trả về trạng thái mới (``queued`` để thử lại hoặc ``failed``)."""
        row = self._conn.execute("SELECT attempts FROM jobs WHERE id = ?", (job_id,)).fetchone()
        attempts = int(row["attempts"]) + 1
        if attempts >= self._max_attempts:
            status, run_after = "failed", None
        else:
            delay = self._delays[min(attempts - 1, len(self._delays) - 1)]
            status, run_after = "queued", _iso(self._clock() + timedelta(seconds=delay))
        self._conn.execute(
            "UPDATE jobs SET status = ?, attempts = ?, run_after = ?, last_error = ?, updated_at = ?"
            " WHERE id = ?",
            (status, attempts, run_after, error[:2000], utcnow(), job_id),
        )
        return status

    def recover_interrupted(self) -> int:
        """Đưa job ``running`` còn sót (app tắt giữa chừng) về ``queued``."""
        cur = self._conn.execute(
            "UPDATE jobs SET status = 'queued', updated_at = ? WHERE status = 'running'", (utcnow(),)
        )
        return cur.rowcount

    def next_due_in(self, *, only: Collection[str] = (), skip: Collection[str] = ()) -> float | None:
        """Số giây tới job ``queued`` gần nhất (trong các ``kind`` của làn); None nếu không còn job nào."""
        kinds, kind_args = _kind_filter(only, skip)
        row = self._conn.execute(
            f"SELECT MIN(COALESCE(run_after, '')) AS t FROM jobs WHERE status = 'queued'{kinds}", kind_args
        ).fetchone()
        if row is None or row["t"] is None:
            return None
        if row["t"] == "":
            return 0.0
        due = datetime.fromisoformat(row["t"].replace("Z", "+00:00"))
        return max(0.0, (due - self._clock()).total_seconds())


class JobWorker:
    """Chạy tuần tự từng job trong làn của mình theo độ ưu tiên; dừng sau job đang làm.

    ``only``: chỉ nhận các ``kind`` này; ``skip``: nhận mọi ``kind`` trừ các ``kind`` này.
    """

    def __init__(
        self,
        queue: JobQueue,
        handlers: dict[str, Handler],
        *,
        only: Collection[str] = (),
        skip: Collection[str] = (),
        idle_poll_s: float = 30,
    ) -> None:
        self._queue = queue
        self._handlers = handlers
        self._only = tuple(only)
        self._skip = tuple(skip)
        self._idle_poll_s = idle_poll_s
        self._stopping = False
        self._wakeup = queue.new_wakeup()

    async def run_once(self) -> bool:
        """Chạy một job nếu có; trả về True nếu đã chạy."""
        job = self._queue.claim_next(only=self._only, skip=self._skip)
        if job is None:
            return False
        handler = self._handlers.get(job.kind)
        try:
            if handler is None:
                raise LookupError(f"Không có handler cho job {job.kind}")
            await handler(job.payload)
        except Exception as exc:
            status = self._queue.fail(job.id, f"{type(exc).__name__}: {exc}")
            log.warning("job_failed", extra={"job_id": job.id, "kind": job.kind, "status": status})
        else:
            self._queue.complete(job.id)
            log.info("job_done", extra={"job_id": job.id, "kind": job.kind})
        return True

    async def run_forever(self) -> None:
        while not self._stopping:
            if await self.run_once():
                continue
            wait = self._queue.next_due_in(only=self._only, skip=self._skip)
            timeout = self._idle_poll_s if wait is None else min(wait, self._idle_poll_s)
            self._wakeup.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wakeup.wait(), timeout=max(timeout, 0.05))

    def stop(self) -> None:
        self._stopping = True
        self._wakeup.set()
