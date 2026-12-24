import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from backend.core.events import EventBus
from backend.core.jobs import JobQueue, JobWorker
from backend.db.database import open_database


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def conn(tmp_path: Path):  # type: ignore[no-untyped-def]
    return open_database(tmp_path / "c.db")


def test_dedupe_while_queued_or_running(conn) -> None:  # type: ignore[no-untyped-def]
    q = JobQueue(conn)
    first = q.enqueue("sync", {"platform": "lichess"}, dedupe_key="sync:lichess")
    assert first is not None
    assert q.enqueue("sync", {"platform": "lichess"}, dedupe_key="sync:lichess") is None
    job = q.claim_next()
    assert job is not None and job.id == first
    assert q.enqueue("sync", {}, dedupe_key="sync:lichess") is None  # đang chạy vẫn chặn
    q.complete(first)
    assert q.enqueue("sync", {}, dedupe_key="sync:lichess") is not None  # xong rồi thì xếp lại được


def test_priority_order(conn) -> None:  # type: ignore[no-untyped-def]
    q = JobQueue(conn)
    q.enqueue("metrics", {}, priority=5)
    q.enqueue("analyze", {}, priority=1)
    job = q.claim_next()
    assert job is not None and job.kind == "analyze"


def test_retry_with_backoff_then_failed(conn) -> None:  # type: ignore[no-untyped-def]
    clock = Clock()
    q = JobQueue(conn, retry_delays_s=[10, 20], max_attempts=3, clock=clock)
    job_id = q.enqueue("sync", {})
    assert job_id is not None
    q.claim_next()
    assert q.fail(job_id, "boom") == "queued"
    assert q.claim_next() is None  # chưa tới hạn
    assert q.next_due_in() == pytest.approx(10)
    clock.now += timedelta(seconds=10)
    assert q.claim_next() is not None
    assert q.fail(job_id, "boom") == "queued"
    clock.now += timedelta(seconds=20)
    q.claim_next()
    assert q.fail(job_id, "boom") == "failed"
    row = conn.execute("SELECT status, attempts, last_error FROM jobs").fetchone()
    assert tuple(row) == ("failed", 3, "boom")


def test_recover_interrupted(conn) -> None:  # type: ignore[no-untyped-def]
    q = JobQueue(conn)
    q.enqueue("analyze", {})
    q.claim_next()
    assert q.recover_interrupted() == 1
    assert q.claim_next() is not None


async def test_worker_runs_handler_and_records_errors(conn) -> None:  # type: ignore[no-untyped-def]
    q = JobQueue(conn)
    seen: list[dict[str, Any]] = []

    async def ok(payload: dict[str, Any]) -> None:
        seen.append(payload)

    async def bad(payload: dict[str, Any]) -> None:
        raise RuntimeError("hỏng")

    worker = JobWorker(q, {"ok": ok, "bad": bad})
    q.enqueue("ok", {"x": 1})
    q.enqueue("bad", {})
    q.enqueue("unknown", {})
    assert await worker.run_once()
    assert await worker.run_once()
    assert await worker.run_once()
    assert not await worker.run_once()
    assert seen == [{"x": 1}]
    statuses = dict(conn.execute("SELECT kind, status FROM jobs").fetchall())
    assert statuses["ok"] == "done"
    assert statuses["bad"] == "queued"  # sẽ thử lại
    errors = dict(conn.execute("SELECT kind, last_error FROM jobs").fetchall())
    assert "hỏng" in errors["bad"]
    assert "LookupError" in errors["unknown"]


def test_lane_filters_claim_and_due(conn) -> None:  # type: ignore[no-untyped-def]
    q = JobQueue(conn)
    q.enqueue("analyze", {}, priority=1)
    q.enqueue("sync", {}, priority=2)
    assert q.next_due_in(skip=("analyze", "sync")) is None
    sync_job = q.claim_next(only=("sync",))
    assert sync_job is not None and sync_job.kind == "sync"
    assert q.claim_next(only=("sync",)) is None
    assert q.next_due_in(only=("sync",)) is None  # job đang chạy không tính
    other = q.claim_next(skip=("sync",))
    assert other is not None and other.kind == "analyze"


async def test_sync_lane_runs_while_analysis_is_busy(conn) -> None:  # type: ignore[no-untyped-def]
    """Job đồng bộ không phải chờ ván đang phân tích (mỗi ván có thể mất hơn 10 phút)."""
    q = JobQueue(conn)
    release = asyncio.Event()
    synced = asyncio.Event()

    async def analyze(payload: dict[str, Any]) -> None:
        await release.wait()

    async def sync(payload: dict[str, Any]) -> None:
        synced.set()

    handlers = {"analyze": analyze, "sync": sync}
    main = JobWorker(q, handlers, skip=("sync",), idle_poll_s=5)
    lane = JobWorker(q, handlers, only=("sync",), idle_poll_s=5)
    q.enqueue("analyze", {}, priority=3)
    tasks = [asyncio.create_task(main.run_forever()), asyncio.create_task(lane.run_forever())]
    try:
        await asyncio.sleep(0.05)  # worker chính đã nhận ván và đang chờ
        q.enqueue("sync", {}, priority=2)  # bấm "Đồng bộ ngay"
        await asyncio.wait_for(synced.wait(), timeout=2)
        analyze_status = conn.execute("SELECT status FROM jobs WHERE kind = 'analyze'").fetchone()[0]
        assert analyze_status == "running"  # đồng bộ chạy xong trong lúc ván vẫn đang phân tích
        release.set()
    finally:
        main.stop()
        lane.stop()
        await asyncio.wait_for(asyncio.gather(*tasks), timeout=2)
    statuses = dict(conn.execute("SELECT kind, status FROM jobs").fetchall())
    assert statuses == {"analyze": "done", "sync": "done"}


async def test_event_bus_isolates_failures() -> None:
    bus = EventBus()
    got: list[int] = []

    async def broken(data: dict[str, Any]) -> None:
        raise ValueError("x")

    async def good(data: dict[str, Any]) -> None:
        got.append(data["game_id"])

    bus.subscribe("game_synced", broken)
    bus.subscribe("game_synced", good)
    await bus.publish("game_synced", {"game_id": 7})
    assert got == [7]
