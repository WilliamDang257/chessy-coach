"""Xuất bảng mức chuẩn vào thư mục dữ liệu của app để trang Mức chuẩn (và so sánh mục tiêu) dùng số mới nhất.

App ưu tiên ``<thư mục dữ liệu>/benchmarks.sqlite`` hơn bảng đóng gói (``backend/goals/gap.py``). Trong lúc
``analyse`` chạy, cứ ``benchmark.publish_every`` ván xong thì dựng lại bảng trong một thread riêng (kết nối
SQLite riêng, WAL) để các engine không phải chờ; khi kết thúc thì dựng thêm một lần.
Ghi qua file tạm rồi đổi tên; app đang mở file thì bỏ qua lần này, lần sau ghi lại.
"""

from __future__ import annotations

import shutil
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from backend.core.config import AppConfig
from backend.goals.gap import BENCHMARKS_FILE
from tools.benchmark_builder.work import build, open_work

Log = Callable[[str], None]


def publish(work: Path, cfg: AppConfig, dirs: list[Path], *, log: Log) -> int:
    """Dựng bảng từ file làm việc rồi chép vào từng thư mục; trả số thư mục ghi được."""
    conn = open_work(work)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / BENCHMARKS_FILE
            build(conn, cfg, out, log=lambda _msg: None)
            written = 0
            for d in dirs:
                try:
                    d.mkdir(parents=True, exist_ok=True)
                    part = d / f"{BENCHMARKS_FILE}.tmp"
                    shutil.copyfile(out, part)
                    part.replace(d / BENCHMARKS_FILE)
                    written += 1
                except OSError as exc:
                    log(f"Không ghi được bảng mức chuẩn vào {d}: {exc}")
            return written
    finally:
        conn.close()


class Publisher:
    """Dựng và xuất bảng định kỳ trong lúc phân tích (không chạy chồng hai lần)."""

    def __init__(self, work: Path, cfg: AppConfig, dirs: list[Path], *, every: int, log: Log) -> None:
        self.work, self.cfg, self.dirs, self.every, self.log = work, cfg, dirs, every, log
        self._last = 0
        self._thread: threading.Thread | None = None

    def _run(self) -> None:
        try:
            n = publish(self.work, self.cfg, self.dirs, log=self.log)
            self.log(f"Đã cập nhật bảng mức chuẩn cho app ({n} thư mục dữ liệu)")
        except (RuntimeError, OSError) as exc:  # chưa có ván nào xong, file bận...
            self.log(f"Chưa cập nhật được bảng mức chuẩn: {exc}")

    def maybe(self, done: int) -> None:
        if self.every <= 0 or done - self._last < self.every:
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._last = done
        self._thread = threading.Thread(target=self._run, name="benchmark-publish", daemon=True)
        self._thread.start()

    def final(self) -> None:
        if self._thread is not None:
            self._thread.join()
        self._run()
