"""Mục tiêu và gap analysis: quy đổi Elo, dải, trọng số, gap, bảng mức chuẩn, API."""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import chess
import pytest
from fastapi.testclient import TestClient

from backend.db.database import open_database, utcnow
from backend.engine.analysis import analyse_game, parse_pgn
from backend.engine.store import save_analysis
from backend.goals import service as goals_service
from backend.goals.gap import Benchmarks, band_for, gap_analysis, gap_value, to_lichess, weight
from backend.goals.metrics import METRICS_VERSION
from backend.tests.test_analysis import CFG, SCHOLAR, scholar_fake_engine
from backend.tests.test_api import client  # noqa: F401  (fixture)
from tools.benchmark_builder.work import BENCH_SCHEMA


def test_rating_conversion_and_band() -> None:
    assert to_lichess(1500, "lichess", "rapid", CFG) == 1500
    assert to_lichess(1200, "chesscom", "rapid", CFG) == 1500  # điểm trong bảng
    assert to_lichess(1400, "chesscom", "rapid", CFG) == 1650  # nội suy giữa (1200, 1500) và (1600, 1800)
    assert to_lichess(3000, "chesscom", "rapid", CFG) == 3000  # ngoài bảng: giữ độ chênh của điểm cuối
    assert band_for(1650, CFG) == "1600-1700"
    assert band_for(500, CFG) == "800-900" and band_for(2900, CFG) == "2100-2200"
    blitz_min = CFG.benchmark.time_class_band_min["blitz"]
    assert band_for(1200, CFG, "blitz") == f"{blitz_min}-{blitz_min + CFG.benchmark.band_width}"
    assert band_for(1200, CFG, "rapid") == "1200-1300"


def test_weight_interpolates_by_band() -> None:
    lo, hi = CFG.goals.weights["blunders_per_game"]
    assert weight("blunders_per_game", "800-900", CFG) == pytest.approx(lo + (hi - lo) * 50 / 1400)
    assert weight("blunders_per_game", "2100-2200", CFG) == pytest.approx(lo + (hi - lo) * 1350 / 1400)


def test_gap_value() -> None:
    # blunder/ván (dir -1): người dùng 2.0, dải 1.3 (p25 0.9, p75 1.7) -> (2.0-1.3)/0.8
    assert gap_value(2.0, 1.3, 0.9, 1.7, -1, 3.0) == pytest.approx(0.875)
    assert gap_value(1.0, 1.3, 0.9, 1.7, -1, 3.0) == 0.0  # đã tốt hơn trung vị
    assert gap_value(0.2, 0.7, 0.68, 0.72, 1, 3.0) == 3.0  # chặn trên
    assert gap_value(0.2, 0.7, 0.7, 0.7, 1, 3.0) == 3.0  # p25 = p75: thiếu hụt => tối đa


def write_benchmarks(path: Path, *, engine: str = "Stockfish 19", depth: int | None = None) -> None:
    db = sqlite3.connect(path)
    db.executescript(BENCH_SCHEMA)
    db.execute(
        "INSERT INTO benchmarks VALUES ('lichess-db-2026-11', '1600-1700', 'rapid',"
        " 'blunders_per_game', 'all', 0.4, 0.6, 0.8, 300, ?, ?, ?)",
        (engine, depth or CFG.engine.metric_depth, METRICS_VERSION),
    )
    db.commit()
    db.close()


def test_benchmarks_status(tmp_path: Path) -> None:
    path = tmp_path / "b.sqlite"
    assert Benchmarks(path, engine_version="Stockfish 19", depth=16).status == "missing"
    write_benchmarks(path)
    ok = Benchmarks(path, engine_version="Stockfish 19", depth=CFG.engine.metric_depth)
    assert ok.status == "ok" and ok.get("1600-1700", "rapid", "blunders_per_game", "all") is not None
    assert ok.bands("rapid") == ["1600-1700"]
    other = Benchmarks(path, engine_version="Stockfish 18", depth=CFG.engine.metric_depth)
    assert other.status == "benchmark_mismatch"
    assert other.get("1600-1700", "rapid", "blunders_per_game", "all") is None


async def test_gap_analysis_with_db(tmp_path: Path) -> None:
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
    bench_path = tmp_path / "b.sqlite"
    write_benchmarks(bench_path)
    bench = Benchmarks(bench_path, engine_version="Stockfish 19", depth=CFG.engine.metric_depth)

    gap = gap_analysis(conn, CFG, bench, platform="lichess", time_class="rapid", target_elo=1650)
    assert gap["band"] == "1600-1700" and gap["sample_games"] == 1
    assert gap["window"]["from"] == "2026-12-01"
    blunders = next(m for m in gap["metrics"] if m["metric"] == "blunders_per_game" and m["phase"] == "all")
    assert blunders["band_median"] == 0.6 and blunders["gap"] == pytest.approx((1.0 - 0.6) / 0.4)
    assert blunders["priority"] is None  # dưới 10 ván: không xếp hạng
    need = CFG.goals.min_sample_games
    assert gap["insufficient_data"] == [{"reason": "few_games", "have": 1, "need": need}]
    assert gap["top_weaknesses"] == []

    blitz = gap_analysis(conn, CFG, bench, platform="lichess", time_class="blitz", target_elo=1650)
    assert {"reason": "no_benchmark_for_time_class", "time_class": "blitz"} in blitz["insufficient_data"]


def test_goals_api(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(goals_service, "BENCHMARKS_PATH", tmp_path / "none.sqlite")
    deadline = (datetime.now(UTC).date() + timedelta(days=180)).isoformat()
    body = {"target_elo": 1900, "platform": "chesscom", "time_class": "rapid", "deadline": deadline,
            "minutes_per_week": 300}  # fmt: skip
    resp = client.post("/api/goals", json=body)
    assert resp.status_code == 201
    goal = resp.json()
    assert goal["target_band"] == band_for(to_lichess(1900, "chesscom", "rapid", CFG), CFG)
    assert goal["baseline_at"] and goal["status"] == "active"
    assert [g["goal_id"] for g in client.get("/api/goals").json()] == [goal["goal_id"]]

    gap = client.get(f"/api/goals/{goal['goal_id']}/gap").json()
    reasons = {r["reason"] for r in gap["insufficient_data"]}
    assert reasons == {"few_games", "missing"}

    past = client.post("/api/goals", json={**body, "deadline": "2020-01-01"})
    assert past.status_code == 400 and past.json()["error"]["code"] == "invalid_deadline"
    assert client.post("/api/goals", json={**body, "platform": "fide"}).status_code == 422

    assert client.delete(f"/api/goals/{goal['goal_id']}").json()["status"] == "abandoned"
    assert client.get("/api/goals").json() == []
    assert client.get("/api/goals/999/gap").status_code == 404
