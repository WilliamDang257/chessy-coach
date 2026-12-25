"""Nạp kho puzzle ở luồng riêng (kết nối SQLite riêng) để API và hàng đợi phân tích vẫn chạy.

Không đi qua hàng đợi ``jobs`` vì hàng đợi chỉ có một worker: nạp vài phút sẽ chặn việc phân tích ván.

Các bước (``progress["stage"]``): ``download`` (tải file về thư mục làm việc, tải tiếp được) → ``import`` (ghi
vào ``stage.db``) → ``sort`` → ``merge`` (gộp vào ``puzzles.sqlite``). Mọi bước lưu điểm dừng trong thư mục
làm việc ``puzzle_import/`` cạnh DB; app tắt giữa chừng thì lần mở sau tự chạy tiếp (``resume_pending``).
Xong thì xóa thư mục làm việc. Chi tiết bước 2-4: ``backend.puzzles.bulk``.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from backend.core.config import AppConfig
from backend.core.download import download_file, iter_lines, text_chunks
from backend.db.database import connect_store
from backend.puzzles.bulk import STAGE_FILE, Stage, merge_stage, sort_stage, stage_rows
from backend.puzzles.store import parse_rows, save_state, store_state

log = logging.getLogger(__name__)

WORK_DIR = "puzzle_import"
SOURCE_FILE = "source.json"


def _is_url(source: str) -> bool:
    return source.startswith(("http://", "https://"))


def _file_name(source: str) -> str:
    return source.split("?")[0].replace("\\", "/").rsplit("/", 1)[-1]


class PuzzleImporter:
    def __init__(self, db_path: Path, cfg: AppConfig) -> None:
        self._db_path = db_path
        self._cfg = cfg
        self._work = db_path.parent / WORK_DIR
        self._task: asyncio.Task[None] | None = None
        self._cancel = threading.Event()
        self.progress: dict[str, Any] | None = None
        self.error: str | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def pending_source(self) -> str | None:
        """Nguồn của lần nạp dở dang (app tắt giữa chừng), nếu có."""
        try:
            data = json.loads((self._work / SOURCE_FILE).read_text(encoding="utf-8"))
        except OSError, ValueError:
            return None
        source = data.get("source")
        return source if isinstance(source, str) and source else None

    def resume_pending(self) -> bool:
        """Mở app: chạy tiếp lần nạp dở dang. False nếu không có."""
        source = self.pending_source()
        if source is None:
            return False
        log.info("puzzle_import_resume")
        return self.start(source)

    def start(self, source: str | None = None) -> bool:
        """Bắt đầu nạp (URL trong config, hoặc file ``.csv``/``.csv.zst``). False nếu đang nạp."""
        if self.running:
            return False
        self._cancel.clear()
        self.error = None
        src = source or self.pending_source() or self._cfg.puzzles.url
        self.progress = {
            "stage": "download" if _is_url(src) else "import",
            "bytes": 0,
            "total_bytes": None,
            "puzzles": 0,
            "merged": 0,
            "merge_total": None,
            "started": time.time(),
        }
        self._task = asyncio.create_task(self._run(src), name="puzzle-import")
        return True

    async def _run(self, source: str) -> None:
        try:
            await asyncio.to_thread(self._import, source)
        except InterruptedError:
            log.info("puzzle_import_paused")
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            log.exception("puzzle_import_failed")
        finally:
            self.progress = None

    def _set(self, **values: Any) -> None:
        if self.progress is not None:
            self.progress.update(values)

    def _on_bytes(self, received: int, total: int | None) -> None:
        self._set(bytes=received, total_bytes=total)

    def _import(self, source: str) -> None:
        cancelled = self._cancel.is_set
        name = _file_name(source)
        if _is_url(source):
            self._work.mkdir(parents=True, exist_ok=True)
            self._write_source(source)
            path = download_file(
                source,
                self._work / name,
                self._cfg.sync.user_agent,
                on_progress=self._on_bytes,
                cancelled=cancelled,
            )
        else:
            path = Path(source)
            path.stat()  # file không có: FileNotFoundError, chưa tạo thư mục làm việc
            self._work.mkdir(parents=True, exist_ok=True)
            self._write_source(source)
        size = path.stat().st_size

        store = connect_store(self._db_path)
        store.execute("PRAGMA cache_size = -200000")  # ~200 MB cho lần gộp lớn
        stage = Stage(self._work / STAGE_FILE)
        try:
            if stage.get("file") != name or stage.get("size") != size:
                stage = self._reset_stage(stage)
                stage.set("file", name)
                stage.set("size", size)
                stage.set("replace", store_state(store) is not None)

            if not stage.get("staged", False):
                self._set(stage="import", bytes=0, total_bytes=size, puzzles=int(stage.get("rows_done", 0)))
                lines = iter_lines(text_chunks(str(path), self._cfg.sync.user_agent, self._on_bytes))
                done = stage_rows(
                    stage,
                    parse_rows(lines),
                    batch_size=self._cfg.puzzles.batch_size,
                    on_batch=lambda n: self._set(puzzles=n),
                    cancelled=cancelled,
                )
                stage.set("staged", True)
                log.info("puzzle_import_staged", extra={"puzzles": done})

            self._set(stage="sort", puzzles=int(stage.get("rows_done", 0)))
            sort_stage(stage, cancelled)

            self._set(stage="merge")
            merge_stage(
                store,
                stage,
                chunk=self._cfg.puzzles.merge_chunk,
                replace=bool(stage.get("replace", False)),
                on_progress=lambda done, total: self._set(merged=done, merge_total=total),
                cancelled=cancelled,
            )
            state = save_state(store, name)
            store.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            log.info("puzzle_import_done", extra={"puzzles": state["count"]})
        finally:
            stage.close()
            store.close()
        shutil.rmtree(self._work, ignore_errors=True)

    def _write_source(self, source: str) -> None:
        (self._work / SOURCE_FILE).write_text(json.dumps({"source": source}), encoding="utf-8")

    def _reset_stage(self, stage: Stage) -> Stage:
        """File nguồn khác lần dở dang trước: bỏ ``stage.db`` cũ và bắt đầu lại."""
        stage.close()
        for suffix in ("", "-wal", "-shm"):
            with contextlib.suppress(FileNotFoundError):
                (self._work / (STAGE_FILE + suffix)).unlink()
        return Stage(self._work / STAGE_FILE)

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
            "paused": not self.running and self.pending_source() is not None,
            "error": self.error,
        }
