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
from backend.goals import service as goals_service
from backend.goals.gap import BENCHMARK_TIME_CLASSES, BENCHMARKS_PATH, Benchmarks, band_min_for
from backend.goals.metrics import METRIC_DIR, METRICS_VERSION, PHASED_METRICS, PHASES

PROGRESS_FILE = "benchmark_progress.json"


def _source(path: Path) -> str:
    """``live``: bảng công cụ dựng bảng xuất vào thư mục dữ liệu; ``bundled``: bảng đóng gói kèm bộ cài."""
    return "bundled" if path == BENCHMARKS_PATH else "live"


def installed_table(path: Path | None = None) -> dict[str, Any]:
    path = path or goals_service.benchmarks_path()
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
    return {"installed": True, "built_at": meta.get("built_at"), "groups": n, "source": _source(path)}


def benchmark_table(cfg: AppConfig, engine_version: str | None, time_class: str) -> dict[str, Any]:
    """Trang Mức chuẩn: p25/trung vị/p75 của mọi chỉ số theo dải Elo cho một thể thức.

    Hiện cả khi bảng dựng bằng engine/độ sâu khác (``status = benchmark_mismatch``): khi đó app không dùng
    bảng để so sánh, nhưng số liệu vẫn xem được.
    """
    path = goals_service.benchmarks_path()
    status = Benchmarks(path, engine_version=engine_version or None, depth=cfg.engine.metric_depth)
    out: dict[str, Any] = {
        "status": status.status,
        **({"detail": status.detail} if status.detail else {}),
        "time_class": time_class,
        "band_min": band_min_for(time_class, cfg),
        "table": installed_table(path),
        "time_classes": [],
        "bands": [],
        "metrics": [],
    }
    if status.status == "missing":
        return out
    db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        meta = dict(db.execute("SELECT key, value FROM meta").fetchall())
        built = db.execute(
            "SELECT DISTINCT engine_version, depth, metrics_version FROM benchmarks"
        ).fetchall()
        present = {r[0] for r in db.execute("SELECT DISTINCT time_class FROM benchmarks")}
        rows = db.execute(
            "SELECT band, metric, phase, p25, median, p75, n_games FROM benchmarks WHERE time_class = ?",
            (time_class,),
        ).fetchall()
    finally:
        db.close()
    out["table"].update(sample_source=meta.get("source"), window_games=meta.get("window_games"))
    if len(built) == 1:
        out["table"].update(engine_version=built[0][0], depth=built[0][1], metrics_version=built[0][2])
    out["current"] = {"engine_version": engine_version, "depth": cfg.engine.metric_depth,
                      "metrics_version": METRICS_VERSION}  # fmt: skip
    out["time_classes"] = [tc for tc in BENCHMARK_TIME_CLASSES if tc in present]
    games: dict[str, int] = {}
    values: dict[tuple[str, str], dict[str, dict[str, float | None]]] = {}
    for band, metric, phase, p25, median, p75, n in rows:
        games[band] = max(games.get(band, 0), n)
        values.setdefault((metric, phase), {})[band] = {"p25": p25, "median": median, "p75": p75}
    out["bands"] = [{"band": b, "games": games[b]} for b in sorted(games, key=lambda b: int(b.split("-")[0]))]
    # Cùng thứ tự trang Mục tiêu: mỗi chỉ số, rồi từng giai đoạn của nó.
    order = [(m, p) for m in METRIC_DIR for p in ("all", *(PHASES if m in PHASED_METRICS else ()))]
    out["metrics"] = [
        {"metric": m, "phase": p, "dir": METRIC_DIR[m], "values": values[(m, p)]}
        for m, p in order
        if (m, p) in values
    ]
    return out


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
