"""Trang Hồ sơ: tổng hợp thông số của người chơi trên cửa sổ ván đã phân tích gần nhất (chỉ để hiển thị).

Độ chính xác từng nước theo công thức công khai của Lichess, tính từ ``wp_drop`` đã lưu (không gọi engine).
Chi tiết và hợp đồng API: ``docs/technical-design.md``, mục Trang Hồ sơ và ``GET /profile``.
"""

from __future__ import annotations

import math
import sqlite3
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from backend.core.config import AppConfig
from backend.goals.gap import BENCHMARK_TIME_CLASSES, Benchmarks, band_for, to_lichess
from backend.goals.service import current_elo
from backend.goals.skills import user_skills, window_game_ids
from backend.openings.book import family_of
from backend.profile import mindset as mindset_profile
from backend.profile import move_notes
from backend.puzzles import store as puzzle_store

PHASES = ("all", "opening", "middlegame", "endgame")
CLASSES = ("best", "good", "inaccuracy", "mistake", "blunder")
PLATFORMS = ("chesscom", "lichess")
SCORE = {"win": 1.0, "draw": 0.5, "loss": 0.0}
ALL_GAMES = 1_000_000  # games=all: không giới hạn cửa sổ

Platform = Literal["all", "chesscom", "lichess"]


def move_accuracy(wp_drop: float) -> float:
    """Độ chính xác một nước (0-100) theo mức giảm xác suất thắng (điểm %), công thức của Lichess."""
    return min(100.0, max(0.0, 103.1668 * math.exp(-0.04354 * max(0.0, wp_drop)) - 3.1669))


def default_time_class(conn: sqlite3.Connection, platform: str) -> str:
    """Thể thức có nhiều ván đã phân tích nhất (trong blitz/rapid/classical); chưa có thì rapid."""
    sql = (
        "SELECT time_class, COUNT(*) AS n FROM games"
        " WHERE counts_for_metrics = 1 AND analysis_status = 'done'"
        " AND time_class IN ('blitz', 'rapid', 'classical')"
        + ("" if platform == "all" else " AND platform = ?")
        + " GROUP BY time_class ORDER BY n DESC LIMIT 1"
    )
    row = conn.execute(sql, () if platform == "all" else (platform,)).fetchone()
    return str(row["time_class"]) if row else "rapid"


def _marks(ids: list[int]) -> str:
    return ",".join("?" * len(ids)) or "NULL"


def _single_platform(conn: sqlite3.Connection, ids: list[int]) -> str | None:
    """Nền tảng chung của mọi ván trong cửa sổ (chesscom/lichess); None nếu trộn, ván nhập tay hoặc rỗng."""
    if not ids:
        return None
    rows = conn.execute(f"SELECT DISTINCT platform FROM games WHERE id IN ({_marks(ids)})", ids).fetchall()
    if len(rows) != 1 or rows[0][0] not in PLATFORMS:
        return None
    return str(rows[0][0])


def move_quality(conn: sqlite3.Connection, ids: list[int]) -> tuple[dict[str, Any], dict[str, float | None]]:
    """Phân bố ``class`` và độ chính xác trên nước của người dùng, cho cả ván và từng giai đoạn."""
    counts: dict[str, dict[str, int]] = {p: dict.fromkeys(CLASSES, 0) for p in PHASES}
    acc_sum: dict[str, float] = dict.fromkeys(PHASES, 0.0)
    acc_n: dict[str, int] = dict.fromkeys(PHASES, 0)
    rows = conn.execute(
        "SELECT phase, class, wp_drop FROM move_analysis"
        f" WHERE is_user_move = 1 AND game_id IN ({_marks(ids)})",
        ids,
    )
    for r in rows:
        acc = move_accuracy(float(r["wp_drop"] or 0.0))
        for phase in ("all", r["phase"]):
            if phase not in counts:
                continue
            counts[phase][r["class"]] = counts[phase].get(r["class"], 0) + 1
            acc_sum[phase] += acc
            acc_n[phase] += 1
    quality: dict[str, Any] = {}
    for phase in PHASES:
        n = acc_n[phase]
        quality[phase] = (
            {"moves": n, **counts[phase], "blunder_rate": round(counts[phase]["blunder"] / n, 4)}
            if n
            else None
        )
    accuracy = {p: (round(acc_sum[p] / acc_n[p], 1) if acc_n[p] else None) for p in PHASES}
    return quality, accuracy


def results_and_openings(
    conn: sqlite3.Connection, ids: list[int], min_games: int
) -> tuple[dict[str, dict[str, int]], dict[str, list[dict[str, Any]]]]:
    results = {c: {"win": 0, "draw": 0, "loss": 0} for c in ("white", "black")}
    groups: dict[tuple[str, str], list[float]] = defaultdict(list)
    for r in conn.execute(f"SELECT color, result, opening_name FROM games WHERE id IN ({_marks(ids)})", ids):
        if r["color"] in results and r["result"] in SCORE:
            results[r["color"]][r["result"]] += 1
            if r["opening_name"]:
                groups[(family_of(r["opening_name"]), r["color"])].append(SCORE[r["result"]])
    scored = sorted(
        (-round(sum(v) / len(v), 3), -len(v), fam, color)
        for (fam, color), v in groups.items()
        if len(v) >= min_games
    )
    ranked: list[dict[str, Any]] = [
        {"family": f, "color": c, "games": -n, "score": -s} for s, n, f, c in scored
    ]
    best = [o for o in ranked[:5] if o["score"] >= 0.5]
    worst = [o for o in reversed(ranked) if o["score"] < 0.5][:5]
    return results, {"best": best, "worst": worst}


def elo_summary(
    conn: sqlite3.Connection, platforms: tuple[str, ...], time_class: str, days: int
) -> list[dict[str, Any]]:
    since = (datetime.now(UTC) - timedelta(days=days)).date().isoformat()
    out = []
    for platform in platforms:
        current = current_elo(conn, platform, time_class)
        if current is None:
            continue
        peak = conn.execute(
            "SELECT MAX(rating) FROM rating_history WHERE platform = ? AND time_class = ?",
            (platform, time_class),
        ).fetchone()[0]
        history = [
            {"date": r["date"], "rating": r["rating"]}
            for r in conn.execute(
                "SELECT date, rating FROM rating_history WHERE platform = ? AND time_class = ? AND date >= ?"
                " ORDER BY date",
                (platform, time_class, since),
            )
        ]
        out.append({"platform": platform, "current": current, "peak": peak, "history": history})
    return out


def trend(conn: sqlite3.Connection, platform: str, time_class: str, days: int) -> list[dict[str, Any]]:
    since = (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [
        {"taken_at": r["taken_at"], "metric": r["metric"], "value": r["value"]}
        for r in conn.execute(
            "SELECT taken_at, metric, value FROM skill_snapshots WHERE platform = ? AND time_class = ?"
            " AND phase = 'all' AND taken_at >= ? ORDER BY taken_at",
            (platform, time_class, since),
        )
    ]


def profile_overview(
    conn: sqlite3.Connection,
    cfg: AppConfig,
    benchmarks: Benchmarks,
    *,
    platform: Platform = "all",
    time_class: str | None = None,
    games: int | None = None,
) -> dict[str, Any]:
    """Dữ liệu trang Hồ sơ; ``games`` None = ``profile.default_games``, 0 = mọi ván đã phân tích."""
    pc = cfg.profile
    tc = time_class or default_time_class(conn, platform)
    requested = pc.default_games if games is None else games
    size = requested or ALL_GAMES
    ids = window_game_ids(conn, platform=platform, time_class=tc, size=size)
    dates = (
        conn.execute(
            f"SELECT MIN(played_at), MAX(played_at) FROM games WHERE id IN ({_marks(ids)})", ids
        ).fetchone()
        if ids
        else (None, None)
    )
    quality, accuracy = move_quality(conn, ids)
    results, openings = results_and_openings(conn, ids, pc.opening_min_games)
    skills, _ = user_skills(conn, cfg, platform=platform, time_class=tc, size=size) if ids else ([], 0)

    elo = elo_summary(conn, PLATFORMS if platform == "all" else (platform,), tc, pc.elo_history_days)
    # Elo hai nền tảng khác thang: chỉ so với mức chuẩn khi cửa sổ ván thuộc đúng một nền tảng. Chọn "all"
    # mà mọi ván đều từ một nền tảng (ví dụ chỉ chơi Chess.com) thì so theo nền tảng đó.
    bench_platform = platform if platform != "all" else _single_platform(conn, ids)
    bench: dict[str, Any] = {"status": benchmarks.status, "band": None, "platform": bench_platform}
    if bench_platform is None or tc not in BENCHMARK_TIME_CLASSES:
        bench["status"] = "unsupported"
    elif benchmarks.status == "ok":
        rating = next((e["current"] for e in elo if e["platform"] == bench_platform), None)
        if rating is None:
            bench["status"] = "no_rating"
        else:
            bench["band"] = band_for(to_lichess(rating, bench_platform, tc, cfg), cfg, tc)

    skill_rows = []
    for s in skills:
        row = s.to_json()
        b = benchmarks.get(bench["band"], tc, s.metric, s.phase) if bench["band"] else None
        row["benchmark"] = {"p25": b.p25, "median": b.median, "p75": b.p75} if b else None
        skill_rows.append(row)

    mind = mindset_profile.profile(conn, cfg)
    return {
        "platform": platform,
        "time_class": tc,
        "games_requested": requested or None,
        "window": {
            "games": len(ids),
            "from": (dates[0] or "")[:10] or None,
            "to": (dates[1] or "")[:10] or None,
        },
        "elo": elo,
        "accuracy": accuracy,
        "move_quality": quality,
        "skills": skill_rows,
        "benchmark": bench,
        "trend": trend(conn, platform, tc, pc.trend_days),
        "results": results,
        "openings": openings,
        "mindset": {
            "games": mind["games"],
            "top": [
                {"label": m["label"], "share": m["share"], "enough": m["enough"]} for m in mind["labels"][:3]
            ],
        },
        "puzzle_ratings": puzzle_store.ratings(conn),
        "move_notes": move_notes.summary(conn, cfg, platform=platform, time_class=tc, size=size),
    }
