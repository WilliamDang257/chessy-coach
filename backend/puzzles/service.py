"""Nạp kho puzzle ở luồng riêng (kết nối SQLite riêng, ghi theo lô) để API và hàng đợi phân tích vẫn chạy.

Không đi qua hàng đợi ``jobs`` vì hàng đợi chỉ có một worker: nạp vài phút sẽ chặn việc phân tích ván.
App tắt giữa chừng thì phần đã nạp vẫn giữ; người dùng bấm nạp lại (ghi đè theo PuzzleId).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
import time
from pathlib import Path
from typing import Any

from backend.core.config import AppConfig
from backend.core.download import iter_lines, text_chunks
from backend.db.database import connect
from backend.puzzles.store import import_rows, parse_rows

log = logging.getLogger(__name__)


class PuzzleImporter:
    def __init__(self, db_path: Path, cfg: AppConfig) -> None:
        self._db_path = db_path
        self._cfg = cfg
        self._task: asyncio.Task[None] | None = None
        self._cancel = threading.Event()
        self.progress: dict[str, Any] | None = None
        self.error: str | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self, source: str | None = None) -> bool:
        """Bắt đầu nạp (URL trong config, hoặc file ``.csv``/``.csv.zst``). False nếu đang nạp."""
        if self.running:
            return False
        self._cancel.clear()
        self.error = None
        src = source or self._cfg.puzzles.url
        self.progress = {
            "stage": "download",
            "bytes": 0,
            "total_bytes": None,
            "puzzles": 0,
            "started": time.time(),
        }
        self._task = asyncio.create_task(self._run(src), name="puzzle-import")
        return True

    async def _run(self, source: str) -> None:
        try:
            await asyncio.to_thread(self._import, source)
        except InterruptedError:
            log.info("puzzle_import_cancelled")
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            log.exception("puzzle_import_failed")
        finally:
            self.progress = None

    def _import(self, source: str) -> None:
        conn = connect(self._db_path)
        conn.execute("PRAGMA cache_size = -200000")  # ~200 MB cho lần nạp lớn
        try:

            def on_bytes(received: int, total: int | None) -> None:
                if self.progress is not None:
                    self.progress.update(bytes=received, total_bytes=total)

            def on_batch(done: int) -> None:
                if self.progress is not None:
                    self.progress["puzzles"] = done

            lines = iter_lines(text_chunks(source, self._cfg.sync.user_agent, on_bytes))
            done = import_rows(
                conn,
                parse_rows(lines),
                batch_size=self._cfg.puzzles.batch_size,
                source=source.split("?")[0].rsplit("/", 1)[-1],
                on_batch=on_batch,
                cancelled=self._cancel.is_set,
            )
            log.info("puzzle_import_done", extra={"puzzles": done})
        finally:
            conn.close()

    def cancel(self) -> None:
        self._cancel.set()

    async def stop(self) -> None:
        self.cancel()
        if self._task is not None:
            with contextlib.suppress(Exception):
                await self._task

    def status(self, state: dict[str, Any] | None) -> dict[str, Any]:
        return {
            "count": (state or {}).get("count", 0),
            "imported_at": (state or {}).get("imported_at"),
            "importing": dict(self.progress) if self.progress is not None else None,
            "error": self.error,
        }
