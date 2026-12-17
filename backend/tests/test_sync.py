"""Adapter Chess.com/Lichess và SyncService với response mẫu (không gọi mạng)."""

import json
from pathlib import Path

import httpx
import pytest

from backend.core.config import load_config
from backend.core.events import EventBus
from backend.core.jobs import JobQueue
from backend.db.database import open_database
from backend.sync.chesscom import ChessComSource
from backend.sync.http import ApiError, get_with_retry
from backend.sync.lichess import LichessSource, parse_rating_history
from backend.sync.pgn_import import parse_pgn_file
from backend.sync.service import store_games
from backend.sync.sync_service import NotConfigured, SyncService
from backend.tests.fixtures.sync_fixtures import (
    CC_ARCHIVES,
    CC_DEC,
    CC_NOV,
    CC_STATS,
    LI_NDJSON,
    LI_RATING_HISTORY,
)

CFG = load_config()


async def no_sleep(_: float) -> None:
    return None


class ChessComServer:
    """Giả lập api.chess.com, hỗ trợ ETag/304 và ghi lại các request."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.months = {"2026/11": (CC_NOV, '"etag-nov"'), "2026/12": (CC_DEC, '"etag-dec"')}

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path.endswith("/games/archives"):
            return httpx.Response(200, json=CC_ARCHIVES)
        if path.endswith("/stats"):
            return httpx.Response(200, json=CC_STATS)
        for month, (body, etag) in self.months.items():
            if path.endswith(f"/games/{month}"):
                if request.headers.get("If-None-Match") == etag:
                    return httpx.Response(304)
                return httpx.Response(200, json=body, headers={"ETag": etag})
        return httpx.Response(404)

    def month_requests(self) -> list[str]:
        return [r.url.path.rsplit("/games/", 1)[1] for r in self.requests if "/games/20" in r.url.path]


def lichess_handler(requests: list[httpx.Request]):  # type: ignore[no-untyped-def]
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.startswith("/api/games/user/"):
            return httpx.Response(200, text=LI_NDJSON, headers={"Content-Type": "application/x-ndjson"})
        if request.url.path.endswith("/rating-history"):
            return httpx.Response(200, json=LI_RATING_HISTORY)
        return httpx.Response(404)

    return handler


@pytest.fixture
def conn(tmp_path: Path):  # type: ignore[no-untyped-def]
    return open_database(tmp_path / "c.db")


# --- HTTP thử lại ---------------------------------------------------------------------


async def test_retry_respects_retry_after_then_succeeds() -> None:
    calls = {"n": 0}
    waits: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "7"})
        if calls["n"] == 2:
            return httpx.Response(503)
        return httpx.Response(200, json={"ok": True})

    async def sleep(s: float) -> None:
        waits.append(s)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        resp = await get_with_retry(client, "https://x/y", delays=[1, 2, 4], sleep=sleep)
    assert resp.json() == {"ok": True}
    assert waits == [7.0, 2]


async def test_retry_gives_up_and_client_errors_fail_fast() -> None:
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))) as client:
        with pytest.raises(ApiError):
            await get_with_retry(client, "https://x", delays=[0, 0], sleep=no_sleep)
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(404))) as client:
        with pytest.raises(ApiError) as exc:
            await get_with_retry(client, "https://x", delays=[0, 0], sleep=no_sleep)
    assert exc.value.status == 404


# --- Chess.com -----------------------------------------------------------------------


async def test_chesscom_sync_maps_games_and_uses_etags(conn) -> None:  # type: ignore[no-untyped-def]
    server = ChessComServer()
    async with httpx.AsyncClient(transport=httpx.MockTransport(server.handler)) as client:
        source = ChessComSource(client, CFG, sleep=no_sleep)
        svc = SyncService(conn, EventBus(), JobQueue(conn), {"chesscom": source})
        svc.set_username("chesscom", "Willy")

        first = await svc.sync("chesscom")
        assert (first.added, first.updated, first.skipped) == (3, 0, 1)  # chess960 bị bỏ qua

        rows = conn.execute(
            "SELECT platform_game_id, color, result, termination, time_class, user_elo, platform_eval"
            " FROM games ORDER BY platform_game_id"
        ).fetchall()
        assert [tuple(r)[:6] for r in rows] == [
            ("1001", "white", "win", "resign", "rapid", 1500),
            ("1003", "black", "win", "timeout", "rapid", 1495),
            ("1004", "black", "draw", "draw", "rapid", 1497),
        ]
        assert json.loads(rows[0]["platform_eval"]) == {"accuracies": {"white": 81.2, "black": 64.0}}
        assert server.requests[0].headers["User-Agent"] == CFG.sync.user_agent

        # Lần 2: chỉ tải từ tháng của ván mới nhất (12), và 304 nhờ ETag
        server.requests.clear()
        second = await svc.sync("chesscom")
        assert (second.added, second.updated) == (0, 0)
        assert server.month_requests() == ["2026/12"]
        assert any(r.headers.get("If-None-Match") == '"etag-dec"' for r in server.requests)

    ratings = conn.execute(
        "SELECT time_class, rating FROM rating_history WHERE platform = 'chesscom'"
        " ORDER BY date DESC, time_class"
    ).fetchall()
    assert ("rapid", 1497) in [tuple(r) for r in ratings]
    assert ("blitz", 1320) in [tuple(r) for r in ratings]


async def test_chesscom_synced_game_dedupes_with_imported_pgn(conn) -> None:  # type: ignore[no-untyped-def]
    server = ChessComServer()
    async with httpx.AsyncClient(transport=httpx.MockTransport(server.handler)) as client:
        svc = SyncService(conn, EventBus(), JobQueue(conn), {"chesscom": ChessComSource(client, CFG)})
        svc.set_username("chesscom", "willy")
        await svc.sync("chesscom")
    parsed, errors = parse_pgn_file(CC_NOV["games"][0]["pgn"], usernames=["willy"], color=None, cfg=CFG)
    assert errors == []
    added, existing = await store_games(conn, EventBus(), [p.record for p in parsed])
    assert added == [] and len(existing) == 1  # nhập lại PGN tải từ Chess.com không tạo ván trùng


async def test_username_change_resets_cursor(conn) -> None:  # type: ignore[no-untyped-def]
    server = ChessComServer()
    async with httpx.AsyncClient(transport=httpx.MockTransport(server.handler)) as client:
        svc = SyncService(conn, EventBus(), JobQueue(conn), {"chesscom": ChessComSource(client, CFG)})
        svc.set_username("chesscom", "willy")
        await svc.sync("chesscom")
        svc.set_username("chesscom", "WILLY")  # khác hoa thường: coi như không đổi
        assert conn.execute("SELECT last_end_time FROM sync_state").fetchone()[0] is not None
        svc.set_username("chesscom", "someone_else")
    assert conn.execute("SELECT last_end_time FROM sync_state").fetchone()[0] is None
    assert conn.execute("SELECT COUNT(*) FROM sync_archive").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM games").fetchone()[0] == 3  # ván cũ vẫn giữ


async def test_sync_error_is_recorded_and_cursor_unchanged(conn) -> None:  # type: ignore[no-untyped-def]
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))) as client:
        svc = SyncService(
            conn, EventBus(), JobQueue(conn), {"chesscom": ChessComSource(client, CFG, sleep=no_sleep)}
        )
        svc.set_username("chesscom", "willy")
        with pytest.raises(ApiError):
            await svc.sync("chesscom")
    state = conn.execute("SELECT last_end_time, last_error FROM sync_state").fetchone()
    assert state["last_end_time"] is None
    assert "ApiError" in state["last_error"]


async def test_sync_not_configured(conn) -> None:  # type: ignore[no-untyped-def]
    svc = SyncService(conn, EventBus(), JobQueue(conn), {})
    with pytest.raises(NotConfigured):
        await svc.sync("lichess")


def test_one_sync_job_per_platform(conn) -> None:  # type: ignore[no-untyped-def]
    svc = SyncService(conn, EventBus(), JobQueue(conn), {})
    svc.set_username("lichess", "willy")
    svc.set_username("chesscom", "willy")
    assert len(svc.enqueue_all()) == 2
    assert svc.enqueue_all() == []


# --- Lichess -------------------------------------------------------------------------


async def test_lichess_sync_stream_and_ratings(conn) -> None:  # type: ignore[no-untyped-def]
    requests: list[httpx.Request] = []
    synced: list[int] = []
    bus = EventBus()

    async def on_synced(data: dict) -> None:  # type: ignore[type-arg]
        synced.append(data["game_id"])

    bus.subscribe("game_synced", on_synced)
    async with httpx.AsyncClient(transport=httpx.MockTransport(lichess_handler(requests))) as client:
        source = LichessSource(client, CFG, token="lip_secret", sleep=no_sleep)
        svc = SyncService(conn, bus, JobQueue(conn), {"lichess": source})
        svc.set_username("lichess", "Willy")
        summary = await svc.sync("lichess")
        assert (summary.added, summary.skipped) == (2, 2)  # aborted + chess960 bị bỏ qua
        assert "since" not in requests[0].url.params
        assert requests[0].headers["Authorization"] == "Bearer lip_secret"
        assert requests[0].url.params["clocks"] == "true"

        await svc.sync("lichess")
        since = int(requests[2].url.params["since"])
        assert since == 1_795_300_000_000 + 600_000 + 1  # sau lastMoveAt của ván mới nhất

    rows = conn.execute(
        "SELECT platform_game_id, result, termination, eco, opening_name FROM games"
    ).fetchall()
    assert [tuple(r) for r in rows] == [
        ("AAAA1111", "win", "checkmate", "C84", "Ruy Lopez: Closed"),
        ("DDDD4444", "draw", "draw", "C84", "Ruy Lopez: Closed"),
    ]
    assert len(synced) == 2


def test_lichess_rating_history_months_zero_based() -> None:
    points = parse_rating_history(LI_RATING_HISTORY)
    assert [(p.time_class, p.date, p.rating) for p in points] == [
        ("rapid", "2026-11-01", 1580),
        ("rapid", "2026-12-03", 1600),
    ]


async def test_chesscom_saves_each_month_so_a_failure_keeps_earlier_months(conn) -> None:  # type: ignore[no-untyped-def]
    server = ChessComServer()
    server.months["2026/12"] = ({}, "")  # tháng 12 lỗi
    base = server.handler

    def failing(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/games/2026/12"):
            return httpx.Response(500)
        return base(request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(failing)) as client:
        svc = SyncService(
            conn, EventBus(), JobQueue(conn), {"chesscom": ChessComSource(client, CFG, sleep=no_sleep)}
        )
        svc.set_username("chesscom", "willy")
        with pytest.raises(ApiError):
            await svc.sync("chesscom")
    state = conn.execute("SELECT last_end_time, last_success_at, last_error FROM sync_state").fetchone()
    assert conn.execute("SELECT COUNT(*) FROM games").fetchone()[0] >= 1  # ván tháng 11 đã lưu
    assert state["last_end_time"] is not None and state["last_end_time"].startswith("2026-11")
    assert state["last_success_at"] is None and "ApiError" in state["last_error"]
    assert [r[0] for r in conn.execute("SELECT month FROM sync_archive")] == ["2026-11"]


async def test_sync_reports_progress_and_announces_finish(conn) -> None:  # type: ignore[no-untyped-def]
    server = ChessComServer()
    bus = EventBus()
    seen_progress: list[list[dict]] = []  # type: ignore[type-arg]
    finished: list[dict] = []  # type: ignore[type-arg]

    async with httpx.AsyncClient(transport=httpx.MockTransport(server.handler)) as client:
        svc = SyncService(conn, bus, JobQueue(conn), {"chesscom": ChessComSource(client, CFG)})

        async def on_synced(_data: dict) -> None:  # type: ignore[type-arg]
            seen_progress.append(svc.progress())

        async def on_finished(data: dict) -> None:  # type: ignore[type-arg]
            finished.append(data)

        bus.subscribe("game_synced", on_synced)
        bus.subscribe("sync_finished", on_finished)
        svc.set_username("chesscom", "willy")
        await svc.sync("chesscom")
        assert svc.progress() == []  # xong thì không còn tiến độ

    assert seen_progress and all(p[0]["platform"] == "chesscom" for p in seen_progress)
    assert seen_progress[-1][0]["total"] == 2  # hai tháng
    assert finished == [{"platform": "chesscom", "added": 3}]
