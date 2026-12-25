"""Chạy truy vấn SQLite ngoài vòng lặp sự kiện.

- ``read``: nhóm luồng, mỗi luồng một kết nối chỉ đọc (WAL cho phép đọc song song trong lúc có nơi đang ghi).
- ``write``: một luồng duy nhất, dùng cho việc tính lâu rồi ghi một ít; các việc ghi ở đây xếp hàng lần lượt.

Lệnh ghi ngắn vẫn chạy trên kết nối của vòng lặp sự kiện (``AppContext.conn``). Dữ liệu đã ghi xong ở đó thấy
được ngay trong lần ``read`` kế tiếp.
"""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from backend.db.database import connect

READ_THREADS = 3


class Database:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._local = threading.local()
        self._opened: list[sqlite3.Connection] = []
        self._reading: list[sqlite3.Connection] = []
        self._readers = ThreadPoolExecutor(
            READ_THREADS, thread_name_prefix="db-read", initializer=self._open, initargs=(True,)
        )
        self._writer = ThreadPoolExecutor(
            1, thread_name_prefix="db-write", initializer=self._open, initargs=(False,)
        )

    def _open(self, read_only: bool) -> None:
        conn = connect(self._path)
        if read_only:
            conn.execute("PRAGMA query_only = ON")
            self._reading.append(conn)
        self._local.conn = conn
        self._opened.append(conn)

    async def read[T](self, fn: Callable[[sqlite3.Connection], T]) -> T:
        return await self._run(self._readers, fn)

    async def write[T](self, fn: Callable[[sqlite3.Connection], T]) -> T:
        return await self._run(self._writer, fn)

    async def _run[T](self, pool: ThreadPoolExecutor, fn: Callable[[sqlite3.Connection], T]) -> T:
        return await asyncio.get_running_loop().run_in_executor(pool, lambda: fn(self._local.conn))

    def close(self) -> None:
        """Dừng nhận việc, ngắt truy vấn đọc đang chạy, chờ việc ghi xong rồi đóng mọi kết nối."""
        for pool in (self._readers, self._writer):
            pool.shutdown(wait=False, cancel_futures=True)
        for conn in list(self._reading):
            conn.interrupt()
        for pool in (self._readers, self._writer):
            pool.shutdown(wait=True)
        for conn in self._opened:
            conn.close()
