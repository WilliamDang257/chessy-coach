"""Hợp đồng API qua TestClient (không có Stockfish: trỏ engine tới đường dẫn không tồn tại)."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.app import create_app
from backend.context import AppContext
from backend.core.config import load_config
from backend.core.paths import InstanceLock, RuntimeInfo, read_runtime, remove_runtime, write_runtime
from backend.core.secrets_store import MemoryStore
from backend.tests.test_pgn_import import LICHESS_GAME, LOCAL_GAME

TOKEN = "test-token"


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    override = tmp_path / "c.toml"
    override.write_text('[engine]\npath = "C:/khong-co/stockfish.exe"\n', encoding="utf-8")
    ctx = AppContext(cfg=load_config(override), data_dir=tmp_path, secrets=MemoryStore(), token=TOKEN)
    app = create_app(ctx, run_background=False)
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        yield c


def test_requires_token(client: TestClient) -> None:
    resp = client.get("/api/health", headers={"Authorization": "Bearer sai"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "unauthorized"
    assert client.get("/api/health").status_code == 200


def test_auth_sets_cookie(client: TestClient) -> None:
    anon = TestClient(client.app)
    assert anon.get("/auth", params={"token": "sai"}).status_code == 401
    resp = anon.get("/auth", params={"token": TOKEN}, follow_redirects=False)
    assert resp.status_code == 303
    assert "httponly" in resp.headers["set-cookie"].lower()
    assert anon.get("/api/health").status_code == 200  # cookie được gửi kèm


def test_rejects_foreign_host(client: TestClient) -> None:
    assert client.get("/api/health", headers={"Host": "evil.example"}).status_code == 400


def test_health_reports_missing_engine(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body["engine"]["available"] is False
    assert body["openings"] > 3000
    assert body["schema_version"] >= 2


def test_import_list_and_detail(client: TestClient) -> None:
    client.put("/api/settings", json={"lichess_username": "willy"})
    resp = client.post("/api/games/import", json={"pgn": LICHESS_GAME + "\n" + LOCAL_GAME})
    body = resp.json()
    assert resp.status_code == 200 and len(body["added"]) == 2 and body["errors"] == []

    again = client.post("/api/games/import", json={"pgn": LOCAL_GAME}).json()
    assert again["added"] == [] and len(again["duplicates"]) == 1

    listing = client.get("/api/games", params={"limit": 1}).json()
    assert listing["total"] == 2 and len(listing["items"]) == 1
    assert listing["items"][0]["played_at"] == "2026-12-01T10:00:00Z"  # mới nhất trước

    detail = client.get(f"/api/games/{body['added'][0]}").json()
    assert detail["platform"] == "lichess" and detail["color"] == "white"
    assert len(detail["moves"]) == 20
    assert detail["moves"][0] == {
        "ply": 1,
        "uci": "e2e4",
        "san": "e4",
        "fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
    }
    assert detail["analysis"] == [] and detail["analysis_status"] == "pending"


def test_import_errors_are_reported(client: TestClient) -> None:
    body = client.post("/api/games/import", json={"pgn": LOCAL_GAME}).json()
    assert body["added"] == [] and body["errors"][0]["code"] == "user_color_unknown"
    resp = client.post("/api/games/import", json={"pgn": ""})
    assert resp.status_code == 422 and resp.json()["error"]["code"] == "invalid_request"


def test_game_not_found_and_reanalyze_without_engine(client: TestClient) -> None:
    resp = client.get("/api/games/999")
    assert resp.status_code == 404 and resp.json()["error"]["code"] == "game_not_found"
    client.post("/api/games/import", json={"pgn": LOCAL_GAME, "color": "black"})
    resp = client.post("/api/games/1/analyze")
    assert resp.status_code == 503 and resp.json()["error"]["code"] == "engine_unavailable"


def test_settings_roundtrip_never_returns_token(client: TestClient) -> None:
    body = client.put(
        "/api/settings",
        json={"language": "en", "chesscom_username": "Willy", "lichess_token": "lip_secret"},
    ).json()
    assert body["language"] == "en" and body["chesscom_username"] == "Willy"
    assert body["has_lichess_token"] is True
    assert "lip_secret" not in str(body)
    assert client.put("/api/settings", json={"lichess_token": ""}).json()["has_lichess_token"] is False
    assert client.put("/api/settings", json={"language": "fr"}).status_code == 422


def test_settings_ui_prefs(client: TestClient) -> None:
    assert client.get("/api/settings").json()["ui_prefs"] == {"sidebar_collapsed": False, "board_scale": 1.0}
    client.put("/api/settings", json={"ui_prefs": {"sidebar_collapsed": True}})
    body = client.put("/api/settings", json={"ui_prefs": {"board_scale": 0.8}}).json()
    assert body["ui_prefs"] == {"sidebar_collapsed": True, "board_scale": 0.8}
    assert client.put("/api/settings", json={"ui_prefs": {"board_scale": 3}}).status_code == 422


def test_settings_theme(client: TestClient) -> None:
    assert client.get("/api/settings").json()["theme"] == "dark"
    assert client.put("/api/settings", json={"theme": "light"}).json()["theme"] == "light"
    assert client.get("/api/settings").json()["theme"] == "light"
    assert client.put("/api/settings", json={"theme": "neon"}).status_code == 422


def test_benchmark_status(client: TestClient, tmp_path: Path) -> None:
    body = client.get("/api/benchmark/status").json()
    assert body["analysis"] is None and "installed" in body["table"]
    snap = {"state": "finished", "updated_at": "2026-12-18T10:00:00Z", "done": 5, "target": 5,
            "run": {"done": 5, "total": 5}, "bands": []}  # fmt: skip
    (tmp_path / "benchmark_progress.json").write_text(json.dumps(snap), encoding="utf-8")
    assert client.get("/api/benchmark/status").json()["analysis"]["state"] == "finished"
    (tmp_path / "benchmark_progress.json").write_text("{dở", encoding="utf-8")
    assert client.get("/api/benchmark/status").json()["analysis"] is None


def test_benchmarks_table_prefers_live_file(client: TestClient, tmp_path: Path) -> None:
    from backend.tests.test_goals import write_benchmarks

    live = tmp_path / "benchmarks.sqlite"  # công cụ dựng bảng xuất vào thư mục dữ liệu
    write_benchmarks(live)
    try:
        body = client.get("/api/benchmarks", params={"time_class": "rapid"}).json()
        assert body["table"]["source"] == "live" and body["time_classes"] == ["rapid"]
        assert body["bands"] == [{"band": "1600-1700", "games": 300}]
        blunders = body["metrics"][0]
        assert (
            blunders["metric"] == "blunders_per_game" and blunders["phase"] == "all" and blunders["dir"] == -1
        )
        assert blunders["values"]["1600-1700"] == {"p25": 0.4, "median": 0.6, "p75": 0.8}
        assert client.get("/api/benchmark/status").json()["table"]["source"] == "live"
        blitz = client.get("/api/benchmarks", params={"time_class": "blitz"}).json()
        assert blitz["bands"] == [] and blitz["band_min"] == 1500
        assert client.get("/api/benchmarks", params={"time_class": "bullet"}).status_code == 422
    finally:
        live.unlink()


def test_sync_endpoints(client: TestClient) -> None:
    resp = client.post("/api/sync", params={"platform": "lichess"})
    assert resp.status_code == 400 and resp.json()["error"]["code"] == "sync_not_configured"
    client.put("/api/settings", json={"lichess_username": "willy"})  # tự xếp job sync
    again = client.post("/api/sync", params={"platform": "lichess"}).json()
    assert again == {"queued": [], "already_running": ["lichess"]}
    status = client.get("/api/sync/status").json()
    assert status["platforms"][0]["username"] == "willy"
    assert status["jobs"]["sync"]["queued"] == 1


def test_current_view(client: TestClient) -> None:
    assert client.get("/api/view/current").json() is None
    fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    resp = client.put("/api/view/current", json={"kind": "game", "ref_id": "1", "ply": 1, "fen": fen})
    assert resp.status_code == 200
    assert client.get("/api/view/current").json()["fen"] == fen
    bad = client.put("/api/view/current", json={"kind": "game", "fen": "khong phai fen"})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid_fen"


def test_ws_requires_token(client: TestClient) -> None:
    anon = TestClient(client.app)
    with pytest.raises(WebSocketDisconnect) as exc, anon.websocket_connect("/api/analysis/stream"):
        pass
    assert exc.value.code == 4401


def test_ws_rejects_bad_messages(client: TestClient) -> None:
    with client.websocket_connect("/api/analysis/stream") as ws:
        ws.send_json({"type": "analyze", "fen": "sai"})
        assert ws.receive_json()["code"] == "invalid_fen"
        ws.send_json({"type": "foo"})
        assert ws.receive_json()["code"] == "bad_message"
        ws.send_json({"type": "analyze", "fen": "8/8/8/8/8/8/8/K6k w - - 0 1"})
        over = ws.receive_json()
        assert (over["type"], over["result"], over["reason"]) == (
            "game_over",
            "1/2-1/2",
            "insufficient_material",
        )
        ws.send_json({"type": "analyze", "fen": "8/8/8/8/8/8/1Q6/K6k w - - 0 1"})
        assert ws.receive_json()["code"] == "engine_unavailable"


def test_runtime_file_and_instance_lock(tmp_path: Path) -> None:
    write_runtime(tmp_path, RuntimeInfo(port=1234, token="t", pid=1))
    assert read_runtime(tmp_path) == RuntimeInfo(1234, "t", 1)
    remove_runtime(tmp_path)
    assert read_runtime(tmp_path) is None

    first = InstanceLock(tmp_path)
    first.acquire()
    from backend.core.paths import AlreadyRunning

    with pytest.raises(AlreadyRunning):
        InstanceLock(tmp_path).acquire()
    first.release()
    second = InstanceLock(tmp_path)
    second.acquire()
    second.release()


def test_explain_endpoint(client: TestClient) -> None:
    client.post("/api/games/import", json={"pgn": LOCAL_GAME, "color": "black"})
    body = client.get("/api/games/1/explain", params={"ply": 1, "depth": "short"}).json()
    # Cùng định dạng với công cụ explain_move: nước của đối thủ (người dùng cầm Đen), chưa phân tích.
    assert body["move"]["uci"] and body["analyzed"] is False and body["by"] == "opponent"
    assert body["presentation"]["template"] == "move_explanation_v1"
    assert body["presentation"]["variant"] == "opponent"

    resp = client.get("/api/games/1/explain", params={"ply": 9999})
    assert resp.status_code == 400 and resp.json()["error"]["code"] == "invalid_ply"
    assert client.get("/api/games/1/explain", params={"ply": 0}).status_code == 422
    assert client.get("/api/games/77/explain", params={"ply": 1}).status_code == 404


def test_list_games_hides_excluded_time_classes(client: TestClient) -> None:
    client.put("/api/settings", json={"lichess_username": "willy"})
    added = client.post("/api/games/import", json={"pgn": LICHESS_GAME + "\n" + LOCAL_GAME}).json()["added"]
    ctx: AppContext = client.app.state.ctx  # type: ignore[attr-defined]
    ctx.conn.execute("UPDATE games SET time_class = 'bullet' WHERE id = ?", (added[0],))
    ctx.conn.execute("UPDATE games SET time_class = 'rapid' WHERE id = ?", (added[1],))

    def ids(**params: object) -> tuple[int, int, list[int]]:
        body = client.get("/api/games", params=params).json()
        return body["total"], body["hidden"], sorted(g["id"] for g in body["items"])

    assert ids() == (2, 0, sorted(added))
    # ván bullet bị ẩn khỏi danh sách nhưng vẫn còn trong DB
    assert ids(exclude_time_class=["bullet", "ultrabullet"]) == (1, 1, [added[1]])
    assert client.get(f"/api/games/{added[0]}").status_code == 200
    assert client.get("/api/games", params={"exclude_time_class": "nope"}).status_code in (400, 422)


def test_list_games_filters_by_result_color_and_text(client: TestClient) -> None:
    client.put("/api/settings", json={"lichess_username": "willy"})
    added = client.post("/api/games/import", json={"pgn": LICHESS_GAME + "\n" + LOCAL_GAME}).json()["added"]
    ctx: AppContext = client.app.state.ctx  # type: ignore[attr-defined]
    sql = (
        "UPDATE games SET result = ?, color = ?, white_name = ?, black_name = 'me', opening_name = ?, eco = ?"
        " WHERE id = ?"
    )
    ctx.conn.execute(sql, ("win", "white", "100%_sure", "Italian Game", "C50", added[0]))
    ctx.conn.execute(sql, ("loss", "black", "someone", "Slav Defense", "D10", added[1]))

    def ids(**params: str) -> list[int]:
        body = client.get("/api/games", params=params).json()
        assert sum(body["results"].values()) == body["total"] == len(body["items"])
        return sorted(g["id"] for g in body["items"])

    assert client.get("/api/games", params={"limit": 1}).json()["results"] == {"win": 1, "draw": 0, "loss": 1}
    assert ids(result="win") == [added[0]] and ids(color="black") == [added[1]]
    assert ids(result="win", color="black") == [] and ids(result="draw") == []
    assert ids(q="italian") == [added[0]] and ids(q=" d10 ") == [added[1]] and ids(q="SOME") == [added[1]]
    # % và _ là chữ thường, không phải ký tự đại diện của LIKE
    assert ids(q="%_") == [added[0]] and ids(q="_") == [added[0]]
    # số ván bị ẩn chỉ tính bộ lọc thể thức, trong phạm vi các bộ lọc còn lại
    ctx.conn.execute("UPDATE games SET time_class = 'bullet' WHERE id = ?", (added[0],))
    body = client.get("/api/games", params={"exclude_time_class": "bullet", "result": "win"}).json()
    assert (body["total"], body["hidden"]) == (0, 1)
    assert client.get("/api/games", params={"result": "nope"}).status_code in (400, 422)


def test_bookmark_game(client: TestClient) -> None:
    client.put("/api/settings", json={"lichess_username": "willy"})
    added = client.post("/api/games/import", json={"pgn": LICHESS_GAME + "\n" + LOCAL_GAME}).json()["added"]
    game_id = added[0]
    assert client.get(f"/api/games/{game_id}").json()["bookmark"] is None

    saved = client.put(f"/api/games/{game_id}/bookmark", json={"note": "  xem lại tàn cuộc  "}).json()
    assert saved["note"] == "xem lại tàn cuộc"
    again = client.put(f"/api/games/{game_id}/bookmark", json={}).json()
    assert again["note"] == "" and again["created_at"] == saved["created_at"]
    assert client.get(f"/api/games/{game_id}").json()["bookmark"]["note"] == ""

    listing = client.get("/api/games", params={"bookmarked": "true"}).json()
    assert listing["total"] == 1 and listing["items"][0]["id"] == game_id
    assert listing["items"][0]["bookmark"] is not None
    others = [g for g in client.get("/api/games").json()["items"] if g["id"] != game_id]
    assert others and all(g["bookmark"] is None for g in others)

    assert client.put("/api/games/999/bookmark", json={}).status_code == 404
    assert client.put(f"/api/games/{game_id}/bookmark", json={"note": "x" * 5000}).status_code == 422
    assert client.delete(f"/api/games/{game_id}/bookmark").json() == {"deleted": True}
    assert client.delete(f"/api/games/{game_id}/bookmark").json() == {"deleted": False}
    assert client.get("/api/games", params={"bookmarked": "true"}).json()["total"] == 0


def test_analysis_progress_for_running_game(client: TestClient) -> None:
    client.put("/api/settings", json={"lichess_username": "willy"})
    game_id = client.post("/api/games/import", json={"pgn": LICHESS_GAME}).json()["added"][0]
    ctx: AppContext = client.app.state.ctx  # type: ignore[attr-defined]
    ctx.conn.execute("UPDATE games SET analysis_status = 'running' WHERE id = ?", (game_id,))
    ctx.analysis.progress[game_id] = {"stage": "positions", "done": 7, "total": 21}

    item = client.get("/api/games").json()["items"][0]
    assert item["analysis_progress"] == {"stage": "positions", "done": 7, "total": 21}
    assert client.get(f"/api/games/{game_id}").json()["analysis_progress"]["done"] == 7

    ctx.analysis.progress.clear()
    ctx.conn.execute("UPDATE games SET analysis_status = 'done' WHERE id = ?", (game_id,))
    assert client.get(f"/api/games/{game_id}").json()["analysis_progress"] is None


def test_tips_params_come_from_config(client: TestClient) -> None:
    body = client.get("/api/tips/params").json()
    ctx: AppContext = client.app.state.ctx  # type: ignore[attr-defined]
    assert body["metric_depth"] == ctx.cfg.engine.metric_depth
    assert body["blunder"] == ctx.cfg.classification.blunder
    assert body["mobility_delta"] == ctx.cfg.explain.mobility_delta
    assert body["new_per_day"] == ctx.cfg.review.new_per_day
    assert body["rep_min_times"] == ctx.cfg.repertoire.min_times
    assert body["tablebase_pieces"] == ctx.cfg.tablebase.max_pieces
    assert all(isinstance(v, int | float) for v in body.values())


def test_tips_placeholders_are_all_provided(client: TestClient) -> None:
    """Mọi {{tham số}} trong nội dung trang Mẹo & thuật ngữ (vi, en) đều có trong /api/tips/params."""
    import json
    import re

    params = client.get("/api/tips/params").json()
    i18n_dir = Path(__file__).resolve().parents[2] / "frontend" / "src" / "i18n"
    for lang in ("vi", "en"):
        terms = json.loads((i18n_dir / f"{lang}.json").read_text(encoding="utf-8"))["tips"]["terms"]
        used = {m for term in terms.values() for m in re.findall(r"\{\{(\w+)\}\}", term["desc"])}
        assert used, lang
        assert used <= set(params), (lang, sorted(used - set(params)))
