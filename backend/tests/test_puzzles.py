"""Kho puzzle: nạp CSV Lichess (cả .zst), chọn bài theo bộ lọc, Elo puzzle theo nhóm, API và get_puzzles."""

import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.db.database import connect_store, open_database
from backend.puzzles.store import (
    PuzzleFilter,
    import_rows,
    parse_rows,
    record_attempt,
    select_puzzles,
    store_state,
)
from backend.tests.test_analysis import CFG
from backend.tests.test_api import client  # noqa: F401  (fixture)

HEADER = "PuzzleId,FEN,Moves,Rating,RatingDeviation,Popularity,NbPlays,Themes,GameUrl,OpeningTags"
ROWS = [
    # Đen đi ...Ra2?? rồi Trắng Rd8# (mate in 1 hàng cuối).
    "00001,r5k1/5ppp/8/8/8/8/5PPP/3R2K1 b - - 0 1,a8a2 d1d8,1500,75,95,5000,backRankMate endgame mate mateIn1"
    " oneMove,https://lichess.org/x,",
    "00002,4k3/8/8/8/8/8/4P3/4K3 b - - 0 1,e8d7 e2e4,1520,80,90,3000,fork middlegame short,https://x,"
    "Sicilian_Defense Sicilian_Defense_Najdorf",
    "00003,4k3/8/8/8/8/8/4P3/4K3 b - - 0 1,e8d7 e2e3,1480,80,85,2000,fork endgame short,https://x,",
    "00004,4k3/8/8/8/8/8/4P3/4K3 b - - 0 1,e8f7 e2e4,1490,80,50,9000,fork middlegame,x,",  # ít phổ biến
    "00005,4k3/8/8/8/8/8/4P3/4K3 b - - 0 1,e8f8 e2e4,1510,80,90,300,fork middlegame,x,",  # ít lượt giải
    "00006,4k3/8/8/8/8/8/4P3/4K3 b - - 0 1,e8e7 e2e4,2100,80,90,5000,fork middlegame,https://x,",  # quá khó
    "broken,row",
]
PUZZLE_CSV = "\n".join([HEADER, *ROWS]) + "\n"
PZ = CFG.puzzles


@pytest.fixture
def conn(tmp_path: Path) -> Any:
    c = open_database(tmp_path / "p.db")
    import_rows(c, parse_rows(PUZZLE_CSV.splitlines()), batch_size=2, source="test.csv")
    yield c
    c.close()


def first(rows: list[Any], k: int) -> list[Any]:
    return rows[:k]


def ids(result: dict[str, Any]) -> list[str]:
    return sorted(p["id"] for p in result["puzzles"])


def test_import_skips_header_and_broken_rows(conn: Any) -> None:
    assert store_state(conn)["count"] == 6  # type: ignore[index]
    themes = {r[0] for r in conn.execute("SELECT theme FROM puzzle_theme WHERE puzzle_id = '00001'")}
    assert themes == {"backRankMate", "endgame", "mate", "mateIn1", "oneMove"}
    assert (
        conn.execute("SELECT opening_tags FROM puzzles WHERE id = '00002'")
        .fetchone()[0]
        .startswith("Sicilian")
    )


def test_select_filters_by_themes_rating_popularity_and_plays(conn: Any) -> None:
    got = select_puzzles(conn, PZ, PuzzleFilter(themes=("fork",), count=10), rng=first)
    assert got["rating_range"] == [1350, 1650] and got["rating_group"] == "fork"
    assert ids(got) == ["00002", "00003"]  # 00004 ít phổ biến, 00005 ít lượt giải, 00006 ngoài khoảng Elo
    both = select_puzzles(conn, PZ, PuzzleFilter(themes=("fork", "middlegame"), count=10), rng=first)
    assert ids(both) == ["00002"]
    excl = select_puzzles(conn, PZ, PuzzleFilter(themes=("fork",), exclude_themes=("endgame",)), rng=first)
    assert ids(excl) == ["00002"]
    hard = select_puzzles(
        conn, PZ, PuzzleFilter(themes=("fork",), rating_min=2000, rating_max=2200), rng=first
    )
    assert ids(hard) == ["00006"]
    anything = select_puzzles(conn, PZ, PuzzleFilter(count=10), rng=first)
    assert ids(anything) == ["00001", "00002", "00003"]


def test_puzzle_json_starts_after_opponent_move(conn: Any) -> None:
    got = select_puzzles(conn, PZ, PuzzleFilter(themes=("mateIn1",)), rng=first)["puzzles"][0]
    assert got["opponent_move"] == {"uci": "a8a2", "san": "Ra2"}
    assert got["solution"] == ["d1d8"] and got["solution_san"] == ["Rd8#"]
    assert got["to_move"] == "white" and got["start_fen"].startswith("6k1/5ppp/8/8/8/8/r4PPP/3R2K1 w")


def test_attempt_updates_overall_and_groups_and_hides_solved(conn: Any) -> None:
    res = record_attempt(conn, PZ, "00002", solved=True, seconds=12.5, revealed=False)
    groups = {r["group"]: r for r in res["ratings"]}
    assert set(groups) == {"overall", "fork"}
    assert groups["overall"]["after"] > 1500 and groups["fork"]["before"] == 1500
    # Nhóm mới khởi đầu bằng rating overall hiện tại.
    res2 = record_attempt(conn, PZ, "00001", solved=False, seconds=None, revealed=False)
    mate = next(r for r in res2["ratings"] if r["group"] == "mate")
    assert mate["before"] == groups["overall"]["after"] and mate["after"] < mate["before"]
    # Xem đáp án = thua dù giải đúng.
    assert record_attempt(conn, PZ, "00003", solved=True, seconds=None, revealed=True)["solved"] is False
    # Bài đã giải đúng bị ẩn trong hide_solved_days.
    got = select_puzzles(
        conn, PZ, PuzzleFilter(themes=("fork",), rating_min=1300, rating_max=1700), rng=first
    )
    assert "00002" not in ids(got)


def wait_import(c: TestClient) -> dict[str, Any]:
    for _ in range(200):
        status: dict[str, Any] = c.get("/api/puzzles/status").json()
        if status["importing"] is None:
            return status
        time.sleep(0.05)
    raise AssertionError("nạp puzzle không xong")


def test_api_import_zst_select_attempt_and_tool(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    from compression import zstd

    tool = client.post("/api/tools/get_puzzles", json={"themes": ["fork"]}).json()
    assert tool["error"]["code"] == "puzzles_not_imported"
    assert client.get("/api/puzzles").json()["error"]["code"] == "puzzles_not_imported"

    src = tmp_path / "lichess_db_puzzle.csv.zst"
    src.write_bytes(zstd.compress(PUZZLE_CSV.encode()))
    assert client.post("/api/puzzles/import", json={"source": str(src)}).json()["started"] is True
    status = wait_import(client)
    assert status["count"] == 6 and status["error"] is None

    got = client.get("/api/puzzles", params={"themes": "fork,middlegame", "count": 5}).json()
    assert [p["id"] for p in got["puzzles"]] == ["00002"]
    attempt = client.post("/api/puzzles/00002/attempt", json={"solved": True, "seconds": 9}).json()
    assert attempt["solved"] is True
    ratings = client.get("/api/puzzles/ratings").json()
    assert ratings[0]["group"] == "overall" and ratings[0]["attempts"] == 1
    assert client.post("/api/puzzles/zzz/attempt", json={"solved": True}).json()["error"]["code"] == (
        "puzzle_not_found"
    )

    tool = client.post(
        "/api/tools/get_puzzles",
        json={"themes": ["mateIn1"], "rating_min": 1400, "rating_max": 1600, "count": 1},
    ).json()
    assert tool["puzzles"][0]["solution_san"] == ["Rd8#"] and "fen" not in tool["puzzles"][0]


def test_import_error_is_reported(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    client.post("/api/puzzles/import", json={"source": str(tmp_path / "missing.csv")})
    status = wait_import(client)
    assert status["error"] and "FileNotFoundError" in status["error"]


# --- nạp lớn qua stage.db (chạy tiếp sau khi tắt app) -----------------------------------------------------


def _theme_rows(c: Any) -> list[tuple[Any, ...]]:
    return [tuple(r) for r in c.execute("SELECT * FROM puzzle_theme ORDER BY puzzle_id, theme")]


def test_bulk_import_resumes_after_stop_and_matches_direct_import(tmp_path: Path, conn: Any) -> None:
    from backend.puzzles.bulk import Stage, merge_stage, sort_stage, stage_rows

    (tmp_path / "bulk").mkdir()
    main = connect_store(tmp_path / "bulk" / "app.db")
    stage = Stage(tmp_path / "stage.db")
    calls = {"n": 0}

    def stop_after_first() -> bool:
        calls["n"] += 1
        return calls["n"] == 1

    with pytest.raises(InterruptedError):
        stage_rows(stage, parse_rows(PUZZLE_CSV.splitlines()), batch_size=2, cancelled=stop_after_first)
    assert stage.get("rows_done") == 2
    stage.close()

    stage = Stage(tmp_path / "stage.db")  # "mở lại app": bỏ qua 2 dòng đã ghi
    assert stage_rows(stage, parse_rows(PUZZLE_CSV.splitlines()), batch_size=2) == 6
    sort_stage(stage)
    with pytest.raises(InterruptedError):  # dừng sau khúc gộp đầu
        merge_stage(main, stage, chunk=2, replace=False, cancelled=lambda: True)
    merge_stage(main, stage, chunk=2, replace=False)
    stage.close()

    assert main.execute("SELECT COUNT(*) FROM puzzles").fetchone()[0] == 6
    assert _theme_rows(main) == _theme_rows(conn)
    main.close()


def test_bulk_replace_rewrites_theme_keys(tmp_path: Path, conn: Any) -> None:
    from backend.puzzles.bulk import Stage, merge_stage, sort_stage, stage_rows

    changed = PUZZLE_CSV.replace("e8d7 e2e4,1520", "e8d7 e2e4,1600")
    stage = Stage(tmp_path / "stage.db")
    stage_rows(stage, parse_rows(changed.splitlines()), batch_size=10)
    sort_stage(stage)
    merge_stage(conn, stage, chunk=3, replace=True)
    stage.close()
    rows = conn.execute("SELECT DISTINCT rating FROM puzzle_theme WHERE puzzle_id = '00002'").fetchall()
    assert [r[0] for r in rows] == [1600]


def test_importer_resumes_pending_work_on_start(tmp_path: Path) -> None:
    import asyncio
    from compression import zstd

    from backend.puzzles.service import PuzzleImporter

    src = tmp_path / "lichess_db_puzzle.csv.zst"
    src.write_bytes(zstd.compress(PUZZLE_CSV.encode()))
    db = tmp_path / "app.db"
    open_database(db).close()

    async def run() -> dict[str, Any]:
        imp = PuzzleImporter(db, CFG)
        imp.start(str(src))
        imp.cancel()  # dừng ở điểm kiểm tra đầu tiên: còn việc dở trong puzzle_import/
        await imp.stop()
        assert imp.pending_source() == str(src)
        assert imp.resume_pending() is True
        assert imp._task is not None
        await imp._task
        return imp.status(store_state(open_database(db)))

    status = asyncio.run(run())
    assert status["count"] == 6 and status["error"] is None and status["paused"] is False
    assert not (tmp_path / "puzzle_import").exists()
