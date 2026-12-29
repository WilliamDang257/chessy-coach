"""Trang Hồ sơ: tổng hợp thông số của người chơi trên cửa sổ ván đã phân tích gần nhất (chỉ để hiển thị).

Độ chính xác từng nước theo công thức công khai của Lichess, tính từ ``wp_drop`` đã lưu (không gọi engine);
gộp theo ván như Lichess (trọng số độ biến động + trung bình điều hòa) rồi lấy trung bình các ván.
Chi tiết và hợp đồng API: ``docs/technical-design.md``, mục Trang Hồ sơ và ``GET /profile``.
"""

from __future__ import annotations

import math
import sqlite3
import statistics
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


def volatility_weights(wp_white: list[float]) -> list[float]:
    """Trọng số từng nước theo độ biến động xác suất thắng quanh nước đó (cách của Lichess).

    ``wp_white``: xác suất thắng theo góc nhìn Trắng của mọi thế cờ (trước mỗi nước và thế cuối),
    nên có ``len(wp_white) - 1`` nước. Cửa sổ trượt cỡ ``clamp(số nước / 10, 2, 8)``; trọng số =
    độ lệch chuẩn của cửa sổ, kẹp trong [0,5; 12]. Các nước đầu dùng cửa sổ đầu tiên.
    """
    moves = len(wp_white) - 1
    if moves < 1:
        return []
    size = min(max(2, moves // 10), 8, len(wp_white))
    windows = [wp_white[:size]] * (size - 2) + [
        wp_white[i : i + size] for i in range(len(wp_white) - size + 1)
    ]
    return [min(12.0, max(0.5, statistics.pstdev(w))) for w in windows[:moves]]


def game_accuracy(moves: list[tuple[float, float]]) -> float | None:
    """Độ chính xác của một nhóm nước trong một ván: (trung bình có trọng số + trung bình điều hòa) / 2.

    ``moves``: (``wp_drop``, trọng số độ biến động). Như Lichess, mỗi nước được cộng 1 điểm (bù sai số
    của phân tích) rồi kẹp 0..100; trung bình điều hòa làm nước hỏng kéo điểm xuống mạnh.
    """
    if not moves:
        return None
    accs = [min(100.0, move_accuracy(drop) + 1.0) for drop, _ in moves]
    weights = [w for _, w in moves]
    weighted = sum(a * w for a, w in zip(accs, weights, strict=True)) / sum(weights)
    harmonic = len(accs) / sum(1.0 / max(a, 1e-6) for a in accs)
    return (weighted + harmonic) / 2


def move_quality(conn: sqlite3.Connection, ids: list[int]) -> tuple[dict[str, Any], dict[str, float | None]]:
    """Phân bố ``class`` và độ chính xác trên nước của người dùng, cho cả ván và từng giai đoạn.

    Độ chính xác của giai đoạn = trung bình theo ván của ``game_accuracy`` trên nước của người dùng
    thuộc giai đoạn đó (ván không có nước nào trong giai đoạn thì không tính).
    """
    counts: dict[str, dict[str, int]] = {p: dict.fromkeys(CLASSES, 0) for p in PHASES}
    n_moves: dict[str, int] = dict.fromkeys(PHASES, 0)
    games: dict[int, list[sqlite3.Row]] = defaultdict(list)
    rows = conn.execute(
        "SELECT m.game_id, m.is_user_move, m.phase, m.class, m.wp_best, m.wp_played, m.wp_drop, g.color"
        f" FROM move_analysis m JOIN games g ON g.id = m.game_id WHERE m.game_id IN ({_marks(ids)})"
        " ORDER BY m.game_id, m.ply",
        ids,
    )
    for r in rows:
        games[r["game_id"]].append(r)

    acc_games: dict[str, list[float]] = {p: [] for p in PHASES}
    for moves in games.values():
        wp_white: list[float] = []
        for r in moves:
            white_moved = (r["color"] == "white") == bool(r["is_user_move"])
            wp_white.append(float(r["wp_best"]) if white_moved else 100.0 - float(r["wp_best"]))
        last = moves[-1]
        last_white = (last["color"] == "white") == bool(last["is_user_move"])
        wp_white.append(float(last["wp_played"]) if last_white else 100.0 - float(last["wp_played"]))
        weights = volatility_weights(wp_white)

        per_phase: dict[str, list[tuple[float, float]]] = {p: [] for p in PHASES}
        for r, weight in zip(moves, weights, strict=True):
            if not r["is_user_move"]:
                continue
            for phase in ("all", r["phase"]):
                if phase not in counts:
                    continue
                counts[phase][r["class"]] = counts[phase].get(r["class"], 0) + 1
                n_moves[phase] += 1
                per_phase[phase].append((float(r["wp_drop"] or 0.0), weight))
        for phase, items in per_phase.items():
            acc = game_accuracy(items)
            if acc is not None:
                acc_games[phase].append(acc)

    quality: dict[str, Any] = {}
    for phase in PHASES:
        n = n_moves[phase]
        quality[phase] = (
            {"moves": n, **counts[phase], "blunder_rate": round(counts[phase]["blunder"] / n, 4)}
            if n
            else None
        )
    accuracy = {p: (round(statistics.fmean(acc_games[p]), 1) if acc_games[p] else None) for p in PHASES}
    return quality, accuracy


def opening_scores(conn: sqlite3.Connection, ids: list[int], min_games: int) -> list[dict[str, Any]]:
    """Điểm trung bình theo (họ khai cuộc, màu quân) đủ ``min_games`` ván, tốt nhất trước."""
    groups: dict[tuple[str, str], list[float]] = defaultdict(list)
    for r in conn.execute(f"SELECT color, result, opening_name FROM games WHERE id IN ({_marks(ids)})", ids):
        if r["color"] in ("white", "black") and r["result"] in SCORE and r["opening_name"]:
            groups[(family_of(r["opening_name"]), r["color"])].append(SCORE[r["result"]])
    scored = sorted(
        (-round(sum(v) / len(v), 3), -len(v), fam, color)
        for (fam, color), v in groups.items()
        if len(v) >= min_games
    )
    return [{"family": f, "color": c, "games": -n, "score": -s} for s, n, f, c in scored]


def results_and_openings(
    conn: sqlite3.Connection, ids: list[int], min_games: int
) -> tuple[dict[str, dict[str, int]], dict[str, list[dict[str, Any]]]]:
    results = {c: {"win": 0, "draw": 0, "loss": 0} for c in ("white", "black")}
    for r in conn.execute(f"SELECT color, result FROM games WHERE id IN ({_marks(ids)})", ids):
        if r["color"] in results and r["result"] in SCORE:
            results[r["color"]][r["result"]] += 1
    ranked = opening_scores(conn, ids, min_games)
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
