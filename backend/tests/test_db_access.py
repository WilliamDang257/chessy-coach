"""Đọc/ghi SQLite ngoài vòng lặp sự kiện (backend/db/access.py)."""

import asyncio
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from backend.core.errors import AppError
from backend.db.access import Database
from backend.db.database import open_database

SLOW = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < ?) SELECT COUNT(*) FROM n"


def _count(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM settings WHERE key LIKE 'k%'").fetchone()[0])


def test_reads_run_off_the_loop_see_commits_and_cannot_write(tmp_path: Path) -> None:
    main = open_database(tmp_path / "c.db")
    db = Database(tmp_path / "c.db")

    async def run() -> None:
        assert await db.read(lambda _c: threading.current_thread().name) != threading.current_thread().name
        main.execute("INSERT INTO settings (key, value) VALUES ('k1', '1')")
        assert await db.read(_count) == 1
        with pytest.raises(sqlite3.OperationalError):
            await db.read(lambda c: c.execute("DELETE FROM settings"))
        await db.write(lambda c: c.execute("INSERT INTO settings (key, value) VALUES ('k2', '1')"))
        assert await db.read(_count) == 2 == _count(main)

        def fail(_c: sqlite3.Connection) -> None:
            raise AppError("x", "y")

        with pytest.raises(AppError):
            await db.read(fail)

    asyncio.run(run())
    db.close()
    main.close()


def test_slow_read_does_not_block_the_loop(tmp_path: Path) -> None:
    open_database(tmp_path / "c.db").close()
    db = Database(tmp_path / "c.db")
    release = threading.Event()

    async def run() -> None:
        # Truy vấn chỉ xong khi vòng lặp còn chạy để mở khóa: bị chặn thì hết giờ.
        slow = asyncio.create_task(db.read(lambda _c: release.wait(10)))
        await asyncio.sleep(0.05)
        assert await db.read(_count) == 0  # luồng khác vẫn đọc được
        release.set()
        assert await slow is True

    asyncio.run(run())
    db.close()


def test_close_interrupts_a_long_read(tmp_path: Path) -> None:
    open_database(tmp_path / "c.db").close()
    db = Database(tmp_path / "c.db")

    async def run() -> None:
        slow = asyncio.create_task(db.read(lambda c: c.execute(SLOW, (10**12,)).fetchone()))
        await asyncio.sleep(0.2)
        started = time.monotonic()
        await asyncio.to_thread(db.close)
        assert time.monotonic() - started < 5
        with pytest.raises(sqlite3.OperationalError):
            await slow

    asyncio.run(run())
