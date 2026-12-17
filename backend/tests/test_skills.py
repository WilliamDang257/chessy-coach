"""Chỉ số kỹ năng: số liệu từng ván, gộp theo cửa sổ, bootstrap, ảnh chụp từ DB."""

from pathlib import Path

import chess
import pytest

from backend.core.events import EventBus
from backend.db.database import open_database, utcnow
from backend.engine.analysis import analyse_game, parse_pgn
from backend.engine.store import save_analysis
from backend.goals.metrics import GameStats, MoveStat, bootstrap, game_stats, window_metrics
from backend.goals.skills import SkillService, take_snapshot, user_skills
from backend.tests.test_analysis import CFG, SCHOLAR, scholar_fake_engine

M = CFG.metrics


def mv(
    user: bool,
    phase: str,
    cls: str = "good",
    *,
    drop: float = 0.0,
    wp: float = 50.0,
    after: float | None = None,
    chance: bool = False,
    missed: bool = False,
    clock: int | None = None,
) -> MoveStat:
    return MoveStat(
        is_user=user,
        phase=phase,  # type: ignore[arg-type]
        move_class=cls,
        wp_best=wp,
        wp_played=after if after is not None else wp - drop,
        wp_drop=drop,
        missed_tactic=missed,
        tactic_chance=chance,
        clock_ms=clock,
    )


def test_game_stats_counts_user_moves_by_phase() -> None:
    moves = [
        mv(True, "opening", drop=2),
        mv(False, "opening", wp=45, after=40),  # đối thủ đi; người dùng còn 60% sau nước này
        mv(True, "middlegame", "blunder", drop=30, wp=85, chance=True, missed=True, clock=20_000),
        mv(False, "middlegame", wp=50),
        mv(True, "endgame", "blunder", drop=25, clock=5_000),
    ]
    s = game_stats(moves, result="loss", termination="timeout", left_theory_ply=5, initial_ms=60_000, cfg=M)
    assert s.moves == {"opening": 1, "middlegame": 1, "endgame": 1}
    assert s.blunders == {"opening": 0, "middlegame": 1, "endgame": 1}
    assert s.tactic_chances["middlegame"] == 1 and s.tactics_missed["middlegame"] == 1
    assert s.wp_end_of_opening == 60.0  # nước cuối của khai cuộc là của đối thủ: lật góc nhìn
    assert s.had_advantage  # wp 85 trước nước thứ 3
    assert s.lost_on_time and not s.won
    assert s.theory_plies == 4
    assert (s.low_time_moves, s.low_time_blunders) == (1, 1)  # chỉ nước còn 5 s < 10% của 60 s


def test_game_ending_in_opening_has_no_end_of_opening_value() -> None:
    s = game_stats([mv(True, "opening")], result="win", termination="checkmate", left_theory_ply=None,
                   initial_ms=None, cfg=M)  # fmt: skip
    assert s.wp_end_of_opening is None and s.theory_plies == 1


def stats(**kw: object) -> GameStats:
    base = {
        "moves": {"opening": 10, "middlegame": 10, "endgame": 0},
        "wp_drop_sum": {"opening": 20.0, "middlegame": 40.0, "endgame": 0.0},
        "blunders": {"opening": 0, "middlegame": 1, "endgame": 0},
        "tactic_chances": {"opening": 0, "middlegame": 2, "endgame": 0},
        "tactics_missed": {"opening": 0, "middlegame": 1, "endgame": 0},
        "theory_plies": 8,
        "wp_end_of_opening": 55.0,
        "had_advantage": True,
        "won": True,
        "lost_on_time": False,
        "low_time_moves": 0,
        "low_time_blunders": 0,
    }
    base.update(kw)
    return GameStats(**base)  # type: ignore[arg-type]


def test_window_metrics() -> None:
    endgame = stats(
        moves={"opening": 10, "middlegame": 10, "endgame": 5},
        blunders={"opening": 0, "middlegame": 0, "endgame": 2},
        wp_drop_sum={"opening": 0.0, "middlegame": 0.0, "endgame": 10.0},
        won=False,
        lost_on_time=True,
    )
    m = window_metrics([stats(), endgame])
    assert m[("blunders_per_game", "all")] == 1.5
    assert m[("blunders_per_game", "endgame")] == 2.0  # chia cho số ván có vào tàn cuộc
    assert m[("avg_wp_drop", "all")] == pytest.approx(70 / 45)
    assert m[("missed_tactic_rate", "middlegame")] == 0.5
    assert ("missed_tactic_rate", "endgame") not in m  # không có cơ hội nào: không tính
    assert m[("conversion_rate", "all")] == 0.5
    assert m[("timeout_loss_rate", "all")] == 0.5
    assert ("low_time_blunder_rate", "all") not in m
    assert window_metrics([]) == {}


def test_bootstrap_ci_collapses_for_identical_games() -> None:
    games = [stats()] * 5
    ci = bootstrap(games, size=5, draws=50, quantiles=(0.1, 0.9))
    assert ci[("blunders_per_game", "all")] == [1.0, 1.0]
    mixed = bootstrap([stats(), stats(blunders={"opening": 0, "middlegame": 3, "endgame": 0})], size=30,
                      draws=200, quantiles=(0.25, 0.5, 0.75))  # fmt: skip
    p25, med, p75 = mixed[("blunders_per_game", "all")]
    assert 1.0 < p25 <= med <= p75 < 3.0


async def test_user_skills_and_snapshot_from_db(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "c.db")
    pgn = '[TimeControl "600"]\n\n' + SCHOLAR
    conn.execute(
        "INSERT INTO games (platform, source, pgn, played_at, time_class, color, result, termination,"
        " left_theory_ply, created_at)"
        " VALUES ('lichess', 'import', ?, '2026-12-01', 'rapid', 'black', 'loss', 'checkmate', 5, ?)",
        (pgn, utcnow()),
    )
    result = await analyse_game(
        parse_pgn(pgn), user_color=chess.BLACK, analyse=scholar_fake_engine(), engine_version="x", cfg=CFG
    )
    save_analysis(conn, 1, result)

    skills, n = user_skills(conn, CFG, platform="lichess", time_class="rapid")
    by = {(s.metric, s.phase): s for s in skills}
    assert n == 1
    assert by[("blunders_per_game", "all")].value == 1.0  # 3...Nf6
    assert by[("theory_depth", "all")].value == 4.0
    assert by[("blunders_per_game", "all")].to_json()["dir"] == -1
    assert user_skills(conn, CFG, platform="chesscom", time_class="rapid")[1] == 0

    taken = take_snapshot(conn, CFG, platform="all", time_class="rapid")
    assert taken is not None
    rows = conn.execute("SELECT COUNT(*) FROM skill_snapshots WHERE taken_at = ?", (taken,)).fetchone()[0]
    assert rows == len(skills)
    assert take_snapshot(conn, CFG, platform="all", time_class="blitz") is None

    bus = EventBus()
    SkillService(tmp_path / "c.db", bus, CFG)
    await bus.publish("game_analyzed", {"game_id": 1})
    platforms = {r[0] for r in conn.execute("SELECT DISTINCT platform FROM skill_snapshots")}
    assert platforms == {"lichess", "all"}
