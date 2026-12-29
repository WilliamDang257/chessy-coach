"""Trọng tâm tuần: curriculum, bộ chọn quy tắc (dự phòng theo sai lầm thật), ràng buộc save_plan, tiến độ."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import chess
import pytest
from fastapi.testclient import TestClient

from backend.db.database import utcnow
from backend.engine.analysis import analyse_game, parse_pgn
from backend.engine.store import save_analysis
from backend.goals import plan as plans
from backend.goals import service as goals_service
from backend.tests.test_analysis import CFG, SCHOLAR, scholar_fake_engine
from backend.tests.test_api import client  # noqa: F401  (fixture)
from backend.tests.test_tools import call, ctx_of


def test_curriculum_maps_metric_phase_and_motif() -> None:
    assert plans.puzzle_themes("blunders_per_game", "middlegame", ["fork", "pin"]) == ["fork", "middlegame"]
    assert plans.puzzle_themes("blunders_per_game", "all", []) == ["hangingPiece"]
    assert plans.puzzle_themes("conversion_rate", "all", ["fork"]) == ["advantage", "endgame"]
    assert plans.puzzle_themes("conversion_rate", "endgame", []) == ["advantage", "endgame"]
    assert plans.puzzle_themes("puzzle_rating:endgame_rook", None, []) == ["rookEndgame"]
    assert plans.valid_metric("puzzle_rating:fork") and not plans.valid_metric("puzzle_rating:nope")
    assert plans.valid_metric("repertoire_recall") and not plans.valid_metric("elo")
    assert plans.monday(date(2026, 12, 20)) == date(2026, 12, 14)


async def add_analysed_game(conn: Any) -> None:
    pgn = '[TimeControl "600"]\n\n' + SCHOLAR
    conn.execute(
        "INSERT INTO games (platform, source, pgn, played_at, time_class, color, result, termination,"
        " left_theory_ply, created_at)"
        " VALUES ('lichess', 'import', ?, '2026-12-01T10:00:00Z', 'rapid', 'black', 'loss', 'checkmate', 5,"
        " ?)",
        (pgn, utcnow()),
    )
    gid = int(conn.execute("SELECT MAX(id) FROM games").fetchone()[0])
    result = await analyse_game(
        parse_pgn(pgn), user_color=chess.BLACK, analyse=scholar_fake_engine(), engine_version="x", cfg=CFG
    )
    save_analysis(conn, gid, result)


def make_goal(client: TestClient, minutes: int = 300) -> int:  # noqa: F811
    deadline = (datetime.now(UTC).date() + timedelta(days=70)).isoformat()
    body = {"target_elo": 1700, "platform": "lichess", "time_class": "rapid", "deadline": deadline,
            "minutes_per_week": minutes}  # fmt: skip
    return int(client.post("/api/goals", json=body).json()["goal_id"])


async def test_improve_and_rules_plan_fall_back_to_mistakes(
    client: TestClient,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(goals_service, "BENCHMARKS_PATH", tmp_path / "none.sqlite")
    conn = ctx_of(client).conn
    await add_analysed_game(conn)
    goal_id = make_goal(client)

    page = client.get("/api/improve").json()
    assert page["goal"]["goal_id"] == goal_id and page["puzzles_imported"] is False
    weak = page["weaknesses"]
    assert weak["source"] == "mistakes" and weak["items"]
    top = weak["items"][0]
    assert top["metric"] == "blunders_per_game" and top["examples"][0]["game_id"] == 1
    assert top["puzzle_themes"]  # luôn có chủ đề (motif hoặc bảng curriculum + giai đoạn)

    plan = page["plan"]
    assert plan["author"] == "rules" and plan["week_start"] == plans.this_week().isoformat()
    budget = plan["budget"]
    assert budget["max_puzzles"] == int(300 // CFG.plan.minutes_per_puzzle)
    total = sum(f["suggested_count"] for f in plan["focus"])
    assert 0 < total <= int(budget["max_puzzles"] * CFG.plan.deep_factor)  # mặc định "ít mà sâu"
    # Đọc lại không tạo kế hoạch mới.
    assert client.get(f"/api/goals/{goal_id}/plan").json()["plan"]["plan_id"] == plan["plan_id"]


def test_save_plan_constraints_and_done_count(
    client: TestClient,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(goals_service, "BENCHMARKS_PATH", tmp_path / "none.sqlite")
    conn = ctx_of(client).conn
    goal_id = make_goal(client, minutes=100)  # 50 bài
    week = plans.this_week().isoformat()
    fork = {"metric": "blunders_per_game", "phase": "middlegame", "puzzle_themes": ["fork", "middlegame"],
            "suggested_count": 30}  # fmt: skip
    rook = {"metric": "conversion_rate", "phase": "endgame", "puzzle_themes": ["rookEndgame"],
            "suggested_count": 30}  # fmt: skip

    over = call(client, "save_plan", {"goal_id": goal_id, "week_start": week, "focus": [fork, rook]})
    assert over["error"]["code"] == "plan_over_budget" and over["error"]["details"]["max_puzzles"] == 50
    bad_metric = call(client, "save_plan", {"goal_id": goal_id, "week_start": week,
                                            "focus": [{**fork, "metric": "elo"}]})  # fmt: skip
    assert bad_metric["error"]["code"] == "invalid_metric"
    bad_theme = call(client, "save_plan", {"goal_id": goal_id, "week_start": week,
                                           "focus": [{**fork, "puzzle_themes": ["forks"]}]})  # fmt: skip
    assert bad_theme["error"]["code"] == "unknown_theme" and bad_theme["error"]["details"]["themes"] == [
        "forks"
    ]
    four = [{**fork, "phase": p} for p in ("all", "opening", "middlegame", "endgame")]
    many = call(client, "save_plan", {"goal_id": goal_id, "week_start": week, "focus": four})
    assert many["error"]["code"] == "too_many_focus"
    twice = call(client, "save_plan", {"goal_id": goal_id, "week_start": week, "focus": [fork, fork]})
    assert twice["error"]["code"] == "duplicate_focus"

    # Thứ tư cũng được: lưu về thứ Hai của tuần đó.
    wednesday = (plans.this_week() + timedelta(days=2)).isoformat()
    body = {"goal_id": goal_id, "week_start": wednesday, "focus": [fork, {**rook, "suggested_count": 20}]}
    saved = call(client, "save_plan", {**body, "note": "n"})
    assert saved["author"] == "claude" and saved["week_start"] == week and len(saved["focus"]) == 2

    # Một lượt giải puzzle fork trung cuộc tuần này tính cho trọng tâm 1; lượt ôn thẻ không tính.
    conn.execute(
        "INSERT INTO puzzles (id, fen, moves, rating, themes) VALUES ('p1', ?, 'e2e4 e7e5', 1500,"
        " 'fork middlegame short')",
        (chess.STARTING_FEN,),
    )
    for source in ("app", "review"):
        conn.execute(
            "INSERT INTO puzzle_attempts (puzzle_id, attempted_at, solved, source) VALUES ('p1', ?, 1, ?)",
            (utcnow(), source),
        )
    view = client.get(f"/api/goals/{goal_id}/plan").json()["plan"]
    assert [f["done_count"] for f in view["focus"]] == [1, 0]
    assert view["focus"][0]["rating_group"] == "fork"
    # Tiến độ đọc trên kết nối chỉ đọc, kể cả khi đã có kế hoạch.
    progress = client.get(f"/api/goals/{goal_id}/progress").json()
    assert [f["done_count"] for f in progress["plan"]["focus"]] == [1, 0]

    # PUT từ app ghi đè; tuần sau tự mang sang kế hoạch không phải của bộ quy tắc.
    put = client.put(f"/api/goals/{goal_id}/plan", json={"focus": [rook]})
    assert put.json()["author"] == "app" and len(put.json()["focus"]) == 1
    nxt = plans.this_week() + timedelta(days=7)
    carried = plans.current_plan(conn, CFG, goal_id, engine_version=None, week_start=nxt)
    assert carried is not None and carried["author"] == "app" and carried["week_start"] == nxt.isoformat()
    assert client.put("/api/goals/999/plan", json={"focus": [rook]}).status_code == 404


async def test_get_progress_trends_ratings_and_forecast(
    client: TestClient,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(goals_service, "BENCHMARKS_PATH", tmp_path / "none.sqlite")
    conn = ctx_of(client).conn
    goal_id = make_goal(client)
    old = (datetime.now(UTC) - timedelta(days=40)).isoformat(timespec="seconds").replace("+00:00", "Z")
    conn.executemany(
        "INSERT INTO skill_snapshots (taken_at, platform, time_class, metric, phase, value, sample_games)"
        " VALUES (?, 'lichess', 'rapid', 'blunders_per_game', 'all', ?, 20)",
        [(old, 1.5), (utcnow(), 1.0)],
    )
    today = datetime.now(UTC).date()
    conn.executemany(
        "INSERT INTO rating_history (platform, time_class, date, rating) VALUES ('lichess', 'rapid', ?, ?)",
        [((today - timedelta(days=d)).isoformat(), 1600 - d) for d in (60, 45, 30, 15, 0)],
    )
    out = call(client, "get_progress", {"goal_id": goal_id, "period": "month"})
    blunders = next(m for m in out["metrics"] if m["metric"] == "blunders_per_game")
    assert blunders["then"] == 1.5 and blunders["value"] == 1.0 and blunders["trend"] == "improved"
    lichess = next(r for r in out["ratings"] if r["platform"] == "lichess")
    assert lichess["rating"] == 1600 and lichess["change"] == 30  # mốc gần nhất trước 30 ngày: 1570
    fc = out["forecast"]
    # 1 Elo/ngày, còn 70 ngày: dự báo 1670 < 1700, cần 10 Elo/tuần.
    assert fc["per_week"] == pytest.approx(7.0) and fc["on_track"] is False and fc["needed_per_week"] == 10.0
    assert out["repertoire_recall"] is None and out["training"]["puzzles"]["attempted"] == 0

    conn.execute("DELETE FROM rating_history")
    assert call(client, "get_progress", {"goal_id": goal_id})["forecast"]["insufficient_data"]["have"] == 0
    assert json.loads(json.dumps(out))  # JSON được


async def test_review_backlog_leaves_room_for_puzzles(
    client: TestClient,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(goals_service, "BENCHMARKS_PATH", tmp_path / "none.sqlite")
    conn = ctx_of(client).conn
    await add_analysed_game(conn)
    goal_id = make_goal(client)
    conn.executemany(
        "INSERT INTO review_cards (fen, answer_moves, kind, source, due, reps, created_at)"
        " VALUES (?, '[\"e2e4\"]', 'mistake', 'app', ?, ?, ?)",
        [(chess.STARTING_FEN, utcnow(), int(i < 400), utcnow()) for i in range(900)],
    )
    plan = client.get("/api/improve").json()["plan"]
    b = plan["budget"]
    assert b["review_cards_due"] == 400 + 7 * CFG.review.new_per_day  # thẻ mới tính theo hạn mức ngày
    assert b["puzzle_minutes"] == 300 * CFG.plan.min_puzzle_share
    assert b["review_minutes"] + b["puzzle_minutes"] == 300
    assert sum(f["suggested_count"] for f in plan["focus"]) > 0

    # Kế hoạch 0 bài do bản cũ lưu được đề xuất lại; kế hoạch người dùng tự đặt thì giữ.
    conn.execute("UPDATE plan_focus SET suggested_count = 0")
    again = client.get(f"/api/goals/{goal_id}/plan").json()["plan"]
    assert again["plan_id"] == plan["plan_id"] and sum(f["suggested_count"] for f in again["focus"]) > 0
    conn.execute("UPDATE plan_focus SET suggested_count = 0")
    conn.execute("UPDATE plans SET author = 'app'")
    kept = client.get(f"/api/goals/{goal_id}/plan").json()["plan"]
    assert sum(f["suggested_count"] for f in kept["focus"]) == 0
