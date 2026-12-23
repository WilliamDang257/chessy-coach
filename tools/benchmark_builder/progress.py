"""Ảnh chụp tiến trình phân tích ván mẫu, ghi ra ``benchmark_progress.json`` để app hiển thị trong Cài đặt.

App không đọc file làm việc của công cụ (có thể nằm ở máy hay thư mục khác); công cụ ghi ảnh chụp vào
thư mục dữ liệu của app sau mỗi ván. Ghi nguyên tử (file tạm rồi đổi tên) để app không đọc phải file dở.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from backend.core.paths import data_dir
from backend.db.database import utcnow

PROGRESS_FILE = "benchmark_progress.json"


def default_data_dirs() -> list[Path]:
    """Thư mục dữ liệu của app bản cài và bản phát triển (bỏ trùng)."""
    return list(dict.fromkeys([data_dir(dev=False), data_dir(dev=True)]))


def default_targets() -> list[Path]:
    return [d / PROGRESS_FILE for d in default_data_dirs()]


def band_counts(
    conn: sqlite3.Connection, time_classes: list[str] | None, per_band: int | None
) -> list[dict[str, Any]]:
    """Số ván xong / còn chờ / lỗi theo (thể thức, dải) và mục tiêu của lần chạy."""
    where, params = "", list(time_classes or [])
    if time_classes:
        where = f" WHERE time_class IN ({','.join('?' * len(time_classes))})"
    rows = conn.execute(
        "SELECT time_class, band, SUM(status = 'done') AS done, SUM(status = 'pending') AS pending,"
        f" SUM(status = 'failed') AS failed FROM samples{where} GROUP BY 1, 2 ORDER BY 1, 2",
        params,
    ).fetchall()
    out = []
    for r in rows:
        done, pending = int(r["done"] or 0), int(r["pending"] or 0)
        target = done + pending if per_band is None else max(done, min(per_band, done + pending))
        out.append({"time_class": r["time_class"], "band": r["band"], "done": done, "pending": pending,
                    "failed": int(r["failed"] or 0), "target": target})  # fmt: skip
    return out


@dataclass
class ProgressWriter:
    conn: sqlite3.Connection
    time_classes: list[str] | None
    per_band: int | None
    workers: int
    targets: list[Path] = field(default_factory=default_targets)
    started_at: str = field(default_factory=utcnow)
    _t0: float = field(default_factory=time.monotonic)

    def write(self, state: str, done: int = 0, total: int = 0) -> None:
        bands = band_counts(self.conn, self.time_classes, self.per_band)
        elapsed = time.monotonic() - self._t0
        rate = elapsed / done if done else None
        snapshot: dict[str, Any] = {
            "state": state,
            "pid": os.getpid(),
            "started_at": self.started_at,
            "updated_at": utcnow(),
            "time_classes": self.time_classes,
            "per_band": self.per_band,
            "workers": self.workers,
            "run": {
                "done": done,
                "total": total,
                "seconds_per_game": round(rate, 1) if rate else None,
                "eta_s": round(rate * (total - done)) if rate and state == "running" else None,
            },
            "done": sum(b["done"] for b in bands),
            "target": sum(b["target"] for b in bands),
            "bands": bands,
        }
        data = json.dumps(snapshot, ensure_ascii=False)
        for path in self.targets:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp")
                tmp.write_text(data, encoding="utf-8")
                tmp.replace(path)
            except OSError:
                continue  # app đang đọc file hoặc thư mục không ghi được: lần sau ghi lại
