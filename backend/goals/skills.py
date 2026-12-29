"""M11: chỉ số kỹ năng của người dùng từ ván đã phân tích, và ảnh chụp ``skill_snapshots``.

Cửa sổ chỉ số = ``metrics.window_games`` ván gần nhất cùng thể thức (và nền tảng, trừ ``all``), chỉ ván
được tính chỉ số và đã phân tích xong. Khoảng tin cậy 80% bằng bootstrap theo ván.
"""

from __future__ import annotations

import asyncio
import io
import logging
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chess
import chess.pgn

from backend.core.config import AppConfig
from backend.core.events import EventBus
from backend.db.database import connect, utcnow
from backend.engine.analysis import MoveRow
from backend.goals.metrics import (
    METRIC_DIR,
    GameStats,
    MetricKey,
    MoveStat,
    bootstrap,
    game_stats,
    initial_time_ms,
    metric_samples,
    tactic_chance,
    window_metrics,
)

log = logging.getLogger(__name__)

SNAPSHOT_TIME_CLASSES = ("blitz", "rapid", "classical")
SNAPSHOT_PLATFORMS = ("chesscom", "lichess", "all")

# Cache kết quả ``user_skills`` (phát lại PGN + bootstrap: ~1 s). Khóa gồm danh sách ván trong cửa sổ nên ván
# mới vào cửa sổ tự đổi khóa; ván phân tích lại (cùng id) thì ``invalidate_skills_cache`` từ sự kiện
# ``game_analyzed``. DB trong bộ nhớ (test) không cache.
_SKILLS_CACHE: dict[tuple[Any, ...], tuple[list[SkillValue], int]] = {}
_SKILLS_CACHE_MAX = 32
_SKILLS_LOCK = threading.Lock()


def invalidate_skills_cache() -> None:
    with _SKILLS_LOCK:
        _SKILLS_CACHE.clear()


def _db_file(conn: sqlite3.Connection) -> str:
    row = conn.execute("PRAGMA database_list").fetchone()
    return str(row[2] or "")


@dataclass(frozen=True)
class SkillValue:
    metric: str
    phase: str
    value: float
    low: float | None
    high: float | None
    sample_games: int
    samples: int  # mẫu số của chính chỉ số này (``metric_samples``)

    def to_json(self) -> dict[str, Any]:
        return {
            "metric": self.metric,
            "phase": self.phase,
            "value": round(self.value, 4),
            "low": round(self.low, 4) if self.low is not None else None,
            "high": round(self.high, 4) if self.high is not None else None,
            "sample_games": self.sample_games,
            "dir": METRIC_DIR[self.metric],
        }


def window_game_ids(conn: sqlite3.Connection, *, platform: str, time_class: str, size: int) -> list[int]:
    sql = (
        "SELECT id FROM games WHERE counts_for_metrics = 1 AND analysis_status = 'done' AND time_class = ?"
        + ("" if platform == "all" else " AND platform = ?")
        + " ORDER BY played_at DESC, id DESC LIMIT ?"
    )
    params: tuple[Any, ...] = (time_class, size) if platform == "all" else (time_class, platform, size)
    return [int(r[0]) for r in conn.execute(sql, params)]


def stats_for_game(conn: sqlite3.Connection, game_id: int, cfg: AppConfig) -> GameStats | None:
    """Số liệu một ván của người dùng từ ``move_analysis`` (phát lại PGN để xét nước ăn lại quân)."""
    g = conn.execute(
        "SELECT pgn, result, termination, left_theory_ply FROM games WHERE id = ?", (game_id,)
    ).fetchone()
    if g is None:
        return None
    game = chess.pgn.read_game(io.StringIO(g["pgn"]))
    if game is None:
        return None
    rows = {
        r["ply"]: r
        for r in conn.execute(
            "SELECT ply, is_user_move, phase, best_uci, wp_best, wp_second, wp_played, wp_drop, class,"
            " missed_tactic, clock_ms FROM move_analysis WHERE game_id = ? ORDER BY ply",
            (game_id,),
        )
    }
    board = game.board()
    moves: list[MoveStat] = []
    for ply, move in enumerate(game.mainline_moves(), 1):
        r = rows.get(ply)
        if r is None:
            return None  # phân tích không đầy đủ
        moves.append(
            MoveStat(
                is_user=bool(r["is_user_move"]),
                phase=r["phase"],
                move_class=r["class"],
                wp_best=r["wp_best"],
                wp_played=r["wp_played"],
                wp_drop=r["wp_drop"],
                missed_tactic=bool(r["missed_tactic"]),
                tactic_chance=tactic_chance(
                    board,
                    chess.Move.from_uci(r["best_uci"]),
                    r["wp_best"],
                    r["wp_second"],
                    cfg.classification,
                ),
                clock_ms=r["clock_ms"],
            )
        )
        board.push(move)
    return game_stats(
        moves,
        result=g["result"],
        termination=g["termination"],
        left_theory_ply=g["left_theory_ply"],
        initial_ms=initial_time_ms(game.headers.get("TimeControl")),
        cfg=cfg.metrics,
    )


def stats_from_rows(
    rows: list[MoveRow],
    positions: list[chess.Board],
    *,
    result: str,
    termination: str | None,
    left_theory_ply: int | None,
    initial_ms: int | None,
    cfg: AppConfig,
) -> GameStats:
    """Số liệu ván từ kết quả ``build_rows`` (benchmark builder: không qua DB)."""
    moves = [
        MoveStat(
            is_user=r.is_user_move,
            phase=r.phase,
            move_class=r.move_class,
            wp_best=r.wp_best,
            wp_played=r.wp_played,
            wp_drop=r.wp_drop,
            missed_tactic=r.missed_tactic,
            tactic_chance=tactic_chance(
                positions[r.ply - 1], r.best, r.wp_best, r.wp_second, cfg.classification
            ),
            clock_ms=r.clock_ms,
        )
        for r in rows
    ]
    return game_stats(
        moves,
        result=result,
        termination=termination,
        left_theory_ply=left_theory_ply,
        initial_ms=initial_ms,
        cfg=cfg.metrics,
    )


def user_skills(
    conn: sqlite3.Connection, cfg: AppConfig, *, platform: str, time_class: str, size: int | None = None
) -> tuple[list[SkillValue], int]:
    """Chỉ số hiện tại kèm khoảng tin cậy 80%; trả (chỉ số, số ván trong cửa sổ).

    ``size``: số ván của cửa sổ, mặc định ``metrics.window_games`` (cửa sổ chuẩn để so với mức chuẩn).
    """
    window = cfg.metrics.window_games if size is None else size
    ids = window_game_ids(conn, platform=platform, time_class=time_class, size=window)
    db_file = _db_file(conn)
    key = (db_file, id(cfg), platform, time_class, tuple(ids))
    if db_file:
        with _SKILLS_LOCK:
            hit = _SKILLS_CACHE.get(key)
        if hit is not None:
            return list(hit[0]), hit[1]
    result = _compute_skills(conn, cfg, ids)
    if db_file:
        with _SKILLS_LOCK:
            if len(_SKILLS_CACHE) >= _SKILLS_CACHE_MAX:
                _SKILLS_CACHE.pop(next(iter(_SKILLS_CACHE)))
            _SKILLS_CACHE[key] = result
    return list(result[0]), result[1]


def _compute_skills(conn: sqlite3.Connection, cfg: AppConfig, ids: list[int]) -> tuple[list[SkillValue], int]:
    stats = [s for s in (stats_for_game(conn, gid, cfg) for gid in ids) if s is not None]
    values = window_metrics(stats)
    samples = metric_samples(stats)
    ci = bootstrap(stats, size=len(stats), draws=cfg.metrics.bootstrap_draws, quantiles=(0.1, 0.9))
    out = [
        SkillValue(
            metric=metric,
            phase=phase,
            value=value,
            low=ci[(metric, phase)][0] if (metric, phase) in ci else None,
            high=ci[(metric, phase)][1] if (metric, phase) in ci else None,
            sample_games=len(stats),
            samples=samples[(metric, phase)],
        )
        for (metric, phase), value in sorted(values.items(), key=_order)
    ]
    return out, len(stats)


def _order(item: tuple[MetricKey, float]) -> tuple[int, int]:
    (metric, phase), _ = item
    metrics = list(METRIC_DIR)
    phases = ["all", "opening", "middlegame", "endgame"]
    return metrics.index(metric), phases.index(phase)


def take_snapshot(
    conn: sqlite3.Connection, cfg: AppConfig, *, platform: str, time_class: str, taken_at: str | None = None
) -> str | None:
    """Lưu ảnh chụp chỉ số hiện tại; None nếu chưa có ván nào trong cửa sổ."""
    skills, n = user_skills(conn, cfg, platform=platform, time_class=time_class)
    if n == 0:
        return None
    taken_at = taken_at or utcnow()
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO skill_snapshots (taken_at, platform, time_class, metric, phase, value,"
            " low, high, sample_games) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (taken_at, platform, time_class, s.metric, s.phase, s.value, s.low, s.high, s.sample_games)
                for s in skills
            ],
        )
    return taken_at


class SkillService:
    """Chụp lại chỉ số sau mỗi ván phân tích xong (sự kiện ``game_analyzed``).

    Tính trong thread riêng với kết nối DB riêng (WAL) để không chặn vòng lặp sự kiện (~1 s mỗi lần).
    """

    def __init__(self, db_path: Path, bus: EventBus, cfg: AppConfig) -> None:
        self._db_path = db_path
        self._cfg = cfg
        bus.subscribe("game_analyzed", self.on_game_analyzed)

    async def on_game_analyzed(self, data: dict[str, Any]) -> None:
        invalidate_skills_cache()
        await asyncio.to_thread(self.snapshot_for_game, int(data["game_id"]))

    def snapshot_for_game(self, game_id: int) -> None:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT platform, time_class, counts_for_metrics FROM games WHERE id = ?", (game_id,)
            ).fetchone()
            if row is None or not row["counts_for_metrics"] or row["time_class"] not in SNAPSHOT_TIME_CLASSES:
                return
            time_class = row["time_class"]
            taken_at = utcnow()
            for platform in (row["platform"], "all"):
                if platform in SNAPSHOT_PLATFORMS:
                    take_snapshot(
                        conn, self._cfg, platform=platform, time_class=time_class, taken_at=taken_at
                    )
        finally:
            conn.close()
        log.info("skills_snapshot", extra={"time_class": time_class})
