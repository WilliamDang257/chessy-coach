"""M11: so chỉ số của người dùng với bảng mức chuẩn của dải mục tiêu (gap analysis).

``gap = clamp(dir * (median - value) / (p75 - p25), 0, max_gap)``, ``priority = gap * weight(metric, dải)``.
Chỉ số có ít mẫu hơn ``goals.min_samples`` nhận ``insufficient_samples`` thay cho gap và không được xếp hạng.
Bảng mức chuẩn (``assets/benchmarks.sqlite``, chỉ đọc) chỉ được dùng khi ``engine_version``, ``depth`` và
``metrics_version`` khớp cấu hình hiện tại; không khớp thì trả ``insufficient_data`` với lý do.
"""

from __future__ import annotations

import itertools
import sqlite3
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.core.config import APP_ROOT, AppConfig
from backend.goals.metrics import METRIC_DIR, METRICS_VERSION
from backend.goals.skills import user_skills, window_game_ids

BENCHMARKS_FILE = "benchmarks.sqlite"
BENCHMARKS_PATH = APP_ROOT / "assets" / BENCHMARKS_FILE  # bảng đóng gói kèm bộ cài
BENCHMARK_TIME_CLASSES = ("blitz", "rapid", "classical")

# Thư mục dữ liệu của app; ``tools.benchmark_builder`` xuất bảng mới nhất vào đây trong lúc phân tích.
_live_dir: Path | None = None


def use_data_dir(directory: Path | None) -> None:
    """Gọi một lần khi app khởi động để ưu tiên bảng do công cụ dựng bảng xuất vào thư mục dữ liệu."""
    global _live_dir
    _live_dir = directory


def live_benchmarks_path() -> Path | None:
    """Bảng trong thư mục dữ liệu (cập nhật liên tục khi đang phân tích ván mẫu), nếu có."""
    if _live_dir is None:
        return None
    path = _live_dir / BENCHMARKS_FILE
    return path if path.is_file() else None


def to_lichess(elo: int, platform: str, time_class: str, cfg: AppConfig) -> int:
    """Elo trên nền tảng của mục tiêu -> thang Lichess của bảng mức chuẩn (nội suy tuyến tính)."""
    if platform == "lichess":
        return elo
    points: list[tuple[int, int]] = (
        getattr(cfg.rating_map, f"chesscom_{time_class}", None) or cfg.rating_map.chesscom_rapid
    )
    if elo <= points[0][0]:
        return round(points[0][1] + (elo - points[0][0]))
    for (x0, y0), (x1, y1) in itertools.pairwise(points):
        if elo <= x1:
            return round(y0 + (y1 - y0) * (elo - x0) / (x1 - x0))
    return round(points[-1][1] + (elo - points[-1][0]))


def band_min_for(time_class: str | None, cfg: AppConfig) -> int:
    """Elo thấp nhất có mức chuẩn của thể thức (``benchmark.time_class_band_min``, mặc định ``band_min``)."""
    b = cfg.benchmark
    return max(b.band_min, b.time_class_band_min.get(time_class or "", b.band_min))


def band_for(lichess_elo: int, cfg: AppConfig, time_class: str | None = None) -> str:
    """Dải mức chuẩn chứa Elo này; ngoài phạm vi (của thể thức, nếu có) thì lấy dải gần nhất."""
    b = cfg.benchmark
    low = min(max(lichess_elo, band_min_for(time_class, cfg)), b.band_max - 1)
    low = b.band_min + (low - b.band_min) // b.band_width * b.band_width
    return f"{low}-{low + b.band_width}"


def weight(metric: str, band: str, cfg: AppConfig) -> float:
    lo_w, hi_w = cfg.goals.weights.get(metric, (1.0, 1.0))
    b = cfg.benchmark
    center = int(band.split("-")[0]) + b.band_width / 2
    t = min(max((center - b.band_min) / max(b.band_max - b.band_min, 1), 0.0), 1.0)
    return lo_w + (hi_w - lo_w) * t


def gap_value(value: float, median: float, p25: float | None, p75: float | None, direction: int,
              max_gap: float) -> float:  # fmt: skip
    shortfall = direction * (median - value)
    if shortfall <= 0:
        return 0.0
    iqr = (p75 - p25) if p75 is not None and p25 is not None else 0.0
    if iqr <= 0:
        return max_gap
    return min(shortfall / iqr, max_gap)


@dataclass(frozen=True)
class BenchmarkRow:
    p25: float | None
    median: float
    p75: float | None
    n_games: int


class Benchmarks:
    """Bảng mức chuẩn chỉ đọc; ``status`` = ``ok`` / ``missing`` / ``benchmark_mismatch``."""

    def __init__(self, path: Path, *, engine_version: str | None, depth: int) -> None:
        self.status = "missing"
        self.detail: dict[str, Any] = {}
        self._rows: dict[tuple[str, str, str, str], BenchmarkRow] = {}
        if not path.is_file():
            return
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            rows = conn.execute(
                "SELECT band, time_class, metric, phase, p25, median, p75, n_games, engine_version, depth,"
                " metrics_version FROM benchmarks"
            ).fetchall()
        finally:
            conn.close()
        if not rows:
            return
        built = {(r[8], r[9], r[10]) for r in rows}
        expected = (engine_version, depth, METRICS_VERSION)
        if built != {expected}:
            self.status = "benchmark_mismatch"
            self.detail = {"built_with": sorted(map(list, built)), "current": list(expected)}
            return
        self.status = "ok"
        self._rows = {(r[0], r[1], r[2], r[3]): BenchmarkRow(r[4], r[5], r[6], r[7]) for r in rows}

    def get(self, band: str, time_class: str, metric: str, phase: str) -> BenchmarkRow | None:
        return self._rows.get((band, time_class, metric, phase))

    def bands(self, time_class: str) -> list[str]:
        return sorted({k[0] for k in self._rows if k[1] == time_class}, key=lambda b: int(b.split("-")[0]))


def top_motifs(conn: sqlite3.Connection, game_ids: list[int], phase: str, limit: int = 3) -> list[str]:
    """Motif hay gặp nhất trong các sai lầm của người dùng (để gợi ý chủ đề luyện)."""
    if not game_ids:
        return []
    marks = ",".join("?" * len(game_ids))
    sql = f"SELECT motif FROM mistakes WHERE motif IS NOT NULL AND game_id IN ({marks})"
    params: list[Any] = list(game_ids)
    if phase != "all":
        sql += " AND phase = ?"
        params.append(phase)
    counts = Counter(r[0] for r in conn.execute(sql, params))
    return [m for m, _ in counts.most_common(limit)]


def gap_analysis(
    conn: sqlite3.Connection,
    cfg: AppConfig,
    benchmarks: Benchmarks,
    *,
    platform: str,
    time_class: str,
    target_elo: int,
) -> dict[str, Any]:
    """Chỉ số hiện tại so với dải mục tiêu, độ ưu tiên và top điểm yếu."""
    target_lichess = to_lichess(target_elo, platform, time_class, cfg)
    band = band_for(target_lichess, cfg, time_class)
    skills, n = user_skills(conn, cfg, platform=platform, time_class=time_class)
    ids = window_game_ids(conn, platform=platform, time_class=time_class, size=cfg.metrics.window_games)
    marks = ",".join("?" * len(ids)) or "NULL"
    window = conn.execute(
        f"SELECT MIN(played_at), MAX(played_at) FROM games WHERE id IN ({marks})", ids
    ).fetchone()
    result: dict[str, Any] = {
        "band": band,
        "target_elo": target_elo,
        "target_lichess_elo": target_lichess,
        "sample_games": n,
        "window": {"from": window[0], "to": window[1]},
        "metrics": [],
        "top_weaknesses": [],
    }
    reasons = []
    if n < cfg.goals.min_sample_games:
        reasons.append({"reason": "few_games", "have": n, "need": cfg.goals.min_sample_games})
    if time_class not in BENCHMARK_TIME_CLASSES:
        reasons.append({"reason": "no_benchmark_for_time_class", "time_class": time_class})
    elif benchmarks.status != "ok":
        reasons.append({"reason": benchmarks.status, **benchmarks.detail})
    elif not benchmarks.bands(time_class):  # bảng dựng trước khi có thể thức này
        reasons.append({"reason": "no_benchmark_for_time_class", "time_class": time_class})
    metrics: list[dict[str, Any]] = []
    for s in skills:
        item = s.to_json()
        bench = benchmarks.get(band, time_class, s.metric, s.phase) if benchmarks.status == "ok" else None
        if bench is not None:
            item.update(
                band_median=round(bench.median, 4),
                band_p25=round(bench.p25, 4) if bench.p25 is not None else None,
                band_p75=round(bench.p75, 4) if bench.p75 is not None else None,
                band_games=bench.n_games,
            )
            need = cfg.goals.min_samples[s.metric]
            if n >= cfg.goals.min_sample_games and s.samples < need:
                item["insufficient_samples"] = {"have": s.samples, "need": need}
            else:
                g = gap_value(
                    s.value, bench.median, bench.p25, bench.p75, METRIC_DIR[s.metric], cfg.goals.max_gap
                )
                item["gap"] = round(g, 3)
                item["priority"] = (
                    round(g * weight(s.metric, band, cfg), 3) if n >= cfg.goals.min_sample_games else None
                )
        metrics.append(item)
    result["metrics"] = metrics
    if reasons:
        result["insufficient_data"] = reasons
    ranked = sorted((m for m in metrics if m.get("priority")), key=lambda m: -m["priority"])
    result["top_weaknesses"] = [
        {
            "metric": m["metric"],
            "phase": m["phase"],
            "priority": m["priority"],
            "focus_topics": top_motifs(conn, ids, m["phase"])
            if m["metric"] in {"blunders_per_game", "missed_tactic_rate"}
            else [],
        }
        for m in ranked[: cfg.goals.top_weaknesses]
    ]
    return result
