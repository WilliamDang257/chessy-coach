"""Chính sách xếp phân tích: ván đồng bộ chỉ phân tích N ván gần nhất được tính chỉ số, mới nhất trước;
ván nhập tay phân tích ngay; người dùng mở ván thì được ưu tiên."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import chess
import pytest

from backend.api.games_query import game_detail, list_games
from backend.core.config import load_config
from backend.core.events import EventBus
from backend.core.jobs import JobQueue
from backend.db.database import open_database
from backend.engine.service import ANALYZE_PRIORITY, USER_PRIORITY, AnalysisService
from backend.engine.stockfish import Line
from backend.sync.games_repo import GameRecord
from backend.sync.service import store_games

PGN = '[Event "x"]\n[TimeControl "600"]\n[Result "1-0"]\n\n1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# 1-0\n'


class NoEngine:
    version = "sf-test"

    async def analyse(self, board: chess.Board, **_: Any) -> list[Line]:  # pragma: no cover
        raise AssertionError("không được gọi")


def record(n: int, *, counts: bool = True, source: str = "sync", tc: str = "600") -> GameRecord:
    return GameRecord(
        platform="chesscom" if source == "sync" else "local",
        platform_game_id=str(n) if source == "sync" else None,
        source=source,  # type: ignore[arg-type]
        pgn=PGN.replace('[Event "x"]', f'[Event "g{n}"]').replace('"600"', f'"{tc}"'),
        played_at=f"2026-01-{n:02d}T10:00:00Z",
        time_class="rapid" if counts else "bullet",
        color="white",
        result="win",
        termination="checkmate",
        eco=None,
        opening_name=None,
        white_name="me",
        black_name="opp",
        user_elo=None,
        opp_elo=None,
        platform_eval=None,
        counts_for_metrics=counts,
        fingerprint=None if source == "sync" else f"fp{n}",
    )


@pytest.fixture
def setup(tmp_path: Path):  # type: ignore[no-untyped-def]
    override = tmp_path / "c.toml"
    override.write_text("[analysis]\nauto_recent_games = 3\nauto_max_age_days = 0\n", encoding="utf-8")
    cfg = load_config(override)
    conn = open_database(tmp_path / "c.db")
    bus = EventBus()
    queue = JobQueue(conn)
    svc = AnalysisService(conn, NoEngine(), queue, bus, cfg)
    svc.register({})
    return conn, bus, queue, svc


def queued_game_ids(conn) -> list[int]:  # type: ignore[no-untyped-def]
    rows = conn.execute(
        "SELECT payload FROM jobs WHERE kind = 'analyze' AND status = 'queued' ORDER BY priority, id"
    )
    return [json.loads(r["payload"])["game_id"] for r in rows]


async def test_sync_queues_only_recent_counted_games_newest_first(setup) -> None:  # type: ignore[no-untyped-def]
    conn, bus, _queue, _svc = setup
    # ván 1..6; ván 5 là bullet (không tính chỉ số)
    added, _ = await store_games(conn, bus, [record(n, counts=n != 5) for n in range(1, 7)])
    assert queued_game_ids(conn) == []  # đồng bộ từng ván không tự xếp phân tích

    await bus.publish("sync_finished", {"platform": "chesscom", "added": len(added)})
    assert queued_game_ids(conn) == [added[5], added[3], added[2]]  # ván 6, 4, 3

    await bus.publish("sync_finished", {"platform": "chesscom", "added": 0})
    assert len(queued_game_ids(conn)) == 3  # không xếp trùng


async def test_failed_or_done_games_are_not_requeued(setup) -> None:  # type: ignore[no-untyped-def]
    conn, bus, _queue, svc = setup
    added, _ = await store_games(conn, bus, [record(n) for n in range(1, 4)])
    conn.execute("UPDATE games SET analysis_status = 'failed' WHERE id = ?", (added[2],))
    conn.execute("UPDATE games SET analysis_status = 'done' WHERE id = ?", (added[1],))
    assert svc.enqueue_recent() == 1
    assert queued_game_ids(conn) == [added[0]]


async def test_imported_games_are_queued_immediately(setup) -> None:  # type: ignore[no-untyped-def]
    conn, bus, _queue, _svc = setup
    added, _ = await store_games(conn, bus, [record(1, source="import")])
    assert queued_game_ids(conn) == added


async def test_opening_a_queued_game_raises_its_priority(setup) -> None:  # type: ignore[no-untyped-def]
    conn, bus, _queue, svc = setup
    added, _ = await store_games(conn, bus, [record(n) for n in range(1, 4)])
    svc.enqueue_recent()
    assert svc.enqueue(added[0], priority=USER_PRIORITY) is None  # đã có trong hàng đợi
    assert queued_game_ids(conn)[0] == added[0]
    prio = conn.execute("SELECT priority FROM jobs WHERE dedupe_key = ?", (svc.dedupe_key(added[0]),))
    assert prio.fetchone()[0] == USER_PRIORITY < ANALYZE_PRIORITY


async def test_api_marks_user_prioritized_games(setup) -> None:  # type: ignore[no-untyped-def]
    conn, bus, _queue, svc = setup
    added, _ = await store_games(conn, bus, [record(n) for n in range(1, 4)])
    svc.enqueue_recent()

    def flags() -> dict[int, bool]:
        return {g["id"]: g["analysis_prioritized"] for g in list_games(conn, limit=10, offset=0)["items"]}

    assert flags() == dict.fromkeys(added, False)
    svc.enqueue(added[0], priority=USER_PRIORITY)  # “Ưu tiên” trên danh sách
    assert flags() == {added[0]: True, added[1]: False, added[2]: False}
    detail = game_detail(conn, added[0])
    assert detail is not None and detail["analysis_prioritized"] is True


async def test_api_status_none_when_not_queued(setup) -> None:  # type: ignore[no-untyped-def]
    conn, bus, _queue, svc = setup
    added, _ = await store_games(conn, bus, [record(n) for n in range(1, 5)])
    svc.enqueue_recent()  # ván 4, 3, 2
    statuses = {g["id"]: g["analysis_status"] for g in list_games(conn, limit=10, offset=0)["items"]}
    assert statuses == {added[0]: "none", added[1]: "pending", added[2]: "pending", added[3]: "pending"}
    detail = game_detail(conn, added[0])
    assert detail is not None and detail["analysis_status"] == "none"
    svc.enqueue(added[0], priority=USER_PRIORITY)
    detail = game_detail(conn, added[0])
    assert detail is not None and detail["analysis_status"] == "pending"


async def test_lowering_n_drops_old_auto_jobs_but_keeps_user_and_import_jobs(setup) -> None:  # type: ignore[no-untyped-def]
    conn, bus, _queue, svc = setup
    added, _ = await store_games(conn, bus, [record(n) for n in range(1, 7)])
    imported, _ = await store_games(conn, bus, [record(7, source="import")])
    # Hàng đợi từ bản cũ (N lớn hơn): mọi ván đồng bộ đều có job tự động; ván 1 do người dùng mở.
    for gid in added:
        svc.enqueue(gid)
    svc.enqueue(added[0], priority=USER_PRIORITY)
    svc.enqueue_recent()  # N = 3: ván nhập (mới nhất, ván 7), 6, 5
    assert sorted(queued_game_ids(conn)) == sorted([added[0], added[5], added[4], imported[0]])


async def test_auto_analysis_skips_games_under_min_base_time(setup) -> None:  # type: ignore[no-untyped-def]
    conn, bus, _queue, svc = setup
    # 3+0 đạt ngưỡng 180 s; 2+2 (blitz theo ước tính nhưng ban đầu 2 phút), không rõ thời gian, 1+0 bị bỏ.
    controls = {1: "180", 2: "120+2", 3: "-", 4: "900+10", 5: "60", 6: "300+3"}
    added, _ = await store_games(conn, bus, [record(n, tc=tc) for n, tc in controls.items()])
    assert svc.enqueue_recent() == 3
    assert queued_game_ids(conn) == [added[5], added[3], added[0]]  # ván 6, 4, 1


async def test_auto_analysis_skips_old_games(tmp_path: Path) -> None:
    override = tmp_path / "c.toml"
    override.write_text("[analysis]\nauto_recent_games = 10\nauto_max_age_days = 90\n", encoding="utf-8")
    conn = open_database(tmp_path / "c.db")
    bus = EventBus()
    svc = AnalysisService(conn, NoEngine(), JobQueue(conn), bus, load_config(override))
    recent = replace(
        record(1), played_at=(datetime.now(UTC) - timedelta(days=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    added, _ = await store_games(conn, bus, [record(2), recent])  # record(2): tháng 1/2026, quá 90 ngày
    assert svc.enqueue_recent() == 1
    assert queued_game_ids(conn) == [added[1]]
