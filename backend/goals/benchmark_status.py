"""Trạng thái bảng mức chuẩn cho trang Cài đặt: bảng đang cài và tiến trình phân tích của công cụ dựng bảng.

Tiến trình lấy từ ``benchmark_progress.json`` do ``tools.benchmark_builder analyse`` ghi vào thư mục dữ liệu.
Ảnh chụp ``running`` không được cập nhật quá ``benchmark.progress_stale_min`` phút thì coi là đã ngừng
(tiến trình bị tắt ngang, không kịp ghi trạng thái cuối).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.core.config import AppConfig
from backend.goals.gap import BENCHMARKS_PATH

PROGRESS_FILE = "benchmark_progress.json"


def installed_table(path: Path = BENCHMARKS_PATH) -> dict[str, Any]:
    if not path.exists():
        return {"installed": False}
    try:
        db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            meta = dict(db.execute("SELECT key, value FROM meta").fetchall())
            n = db.execute("SELECT COUNT(DISTINCT band || time_class) FROM benchmarks").fetchone()[0]
        finally:
            db.close()
    except sqlite3.Error:
        return {"installed": False}
    return {"installed": True, "built_at": meta.get("built_at"), "groups": n}


def read_progress(data_dir: Path, cfg: AppConfig, now: datetime | None = None) -> dict[str, Any] | None:
    path = data_dir / PROGRESS_FILE
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    if data.get("state") == "running":
        try:
            updated = datetime.fromisoformat(str(data["updated_at"]))
        except KeyError, ValueError:
            return data
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=UTC)
        age_min = ((now or datetime.now(UTC)) - updated).total_seconds() / 60
        if age_min > cfg.benchmark.progress_stale_min:
            data["state"] = "stalled"
            if isinstance(data.get("run"), dict):
                data["run"]["eta_s"] = None
    return data


def benchmark_status(data_dir: Path, cfg: AppConfig) -> dict[str, Any]:
    return {"table": installed_table(), "analysis": read_progress(data_dir, cfg)}
