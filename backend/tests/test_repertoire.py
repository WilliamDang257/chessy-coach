"""Repertoire suy ra từ ván: ngưỡng, loại thể thức, đánh giá engine, ghim/bỏ, thẻ ôn khai cuộc."""

from typing import Any

import chess
from fastapi.testclient import TestClient

from backend.openings.repertoire import collect_nodes, rebuild
from backend.tests.test_analysis import CFG
from backend.tests.test_api import client  # noqa: F401  (fixture)
from backend.tests.test_tools import ctx_of

ITALIAN = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 *"
SCOTCH = "1. e4 e5 2. Nf3 Nc6 3. d4 exd4 *"
SICILIAN = "1. e4 c5 2. Nf3 d6 *"


def add_game(conn: Any, pgn: str, color: str, result: str = "win", time_class: str = "rapid") -> int:
    conn.execute(
        "INSERT INTO games (platform, source, pgn, played_at, time_class, color, result, created_at)"
        " VALUES ('local', 'import', ?, '2026-12-01T10:00:00Z', ?, ?, ?, '2026-12-01T10:00:00Z')",
        (pgn, time_class, color, result),
    )
    return int(conn.execute("SELECT MAX(id) FROM games").fetchone()[0])


def epd_after(*sans: str) -> str:
    board = chess.Board()
    for san in sans:
        board.push_san(san)
    return board.epd()


def test_nodes_need_enough_games_and_share(client: TestClient) -> None:  # noqa: F811
    conn = ctx_of(client).conn
    for _ in range(3):
        add_game(conn, ITALIAN, "white")
    add_game(conn, SCOTCH, "white", "loss")
    for _ in range(5):
        add_game(conn, SICILIAN, "white", time_class="bullet")  # bullet không tính
    nodes = {(n.epd, n.move_uci): n for n in collect_nodes(conn, CFG)}
    start = nodes[(chess.Board().epd(), "e2e4")]
    assert start.times == 4 and start.share == 1.0 and start.score == 0.75 and start.ply == 1
    assert (epd_after("e4", "e5"), "g1f3") in nodes
    # 3.Bc4 chiếm 3/4 = 75% ≥ 60% và đi đủ 3 lần.
    assert nodes[(epd_after("e4", "e5", "Nf3", "Nc6"), "f1c4")].share == 0.75
    assert all(n.color == "white" for n in nodes.values())  # thế Đen phải đi không phải của người dùng


def test_rebuild_engine_verdict_cards_and_user_status(client: TestClient) -> None:  # noqa: F811
    conn = ctx_of(client).conn
    ids = [add_game(conn, ITALIAN, "white") for _ in range(3)]
    epd = epd_after("e4", "e5", "Nf3", "Nc6")
    conn.execute(
        "INSERT INTO move_analysis (game_id, ply, is_user_move, phase, epd_before, move_uci, best_uci,"
        " wp_best,"
        " wp_played, wp_drop, class, engine_version, depth) VALUES (?, 5, 1, 'opening', ?, 'f1c4', 'd2d4',"
        " 55, 40, 15, 'mistake', 'fake', 18)",
        (ids[0], epd),
    )
    result = rebuild(conn, CFG)
    assert result["added"] == 3 and result["removed"] == 0
    nodes = client.get("/api/repertoire").json()
    weak = client.get("/api/repertoire", params={"weak": True}).json()
    assert (
        [n["move_san"] for n in weak] == ["Bc4"]
        and weak[0]["best_san"] == "d4"
        and weak[0]["engine_ok"] is False
    )
    assert len(nodes) == 3

    def cards() -> dict[int, Any]:
        rows = conn.execute("SELECT * FROM review_cards WHERE kind = 'opening'").fetchall()
        return {r["repertoire_id"]: r for r in rows}

    # Chỉ nút yếu có thẻ; đáp án là nước của engine.
    assert list(cards()) == [weak[0]["id"]] and cards()[weak[0]["id"]]["answer_moves"] == '["d2d4"]'

    # Ghim nút đầu: có thẻ (đáp án là nước quen dùng). Ôn một lần rồi bỏ nút: ẩn khỏi danh sách,
    # thẻ tạm ẩn (giữ lịch sử), tính lại không đưa về.
    start = next(n for n in nodes if n["ply"] == 1)
    client.put(f"/api/repertoire/{start['id']}", json={"status": "pinned"})
    assert cards()[start["id"]]["answer_moves"] == '["e2e4"]'
    conn.execute("UPDATE review_cards SET reps = 1 WHERE repertoire_id = ?", (start["id"],))
    assert (
        client.put(f"/api/repertoire/{start['id']}", json={"status": "removed"}).json()["user_status"]
        == "removed"
    )
    rebuild(conn, CFG)
    assert start["id"] not in {n["id"] for n in client.get("/api/repertoire").json()}
    assert cards()[start["id"]]["suspended"] == 1

    # Ghim một nút rồi xóa hết ván: nút ghim còn, nút suy luận bị xóa.
    knight = next(n for n in nodes if n["move_san"] == "Nf3")
    client.put(f"/api/repertoire/{knight['id']}", json={"status": "pinned"})
    conn.execute("DELETE FROM games")
    assert rebuild(conn, CFG)["removed"] == 1  # chỉ Bc4 (Nf3 ghim, e4 đã bỏ)
    left = {n["move_san"] for n in client.get("/api/repertoire").json()}
    assert left == {"Nf3"}
    assert (
        client.put("/api/repertoire/9999", json={"status": None}).json()["error"]["code"]
        == "repertoire_not_found"
    )


def test_lookup_knowledge_reports_repertoire(client: TestClient) -> None:  # noqa: F811
    conn = ctx_of(client).conn
    for _ in range(3):
        add_game(conn, ITALIAN, "white")
    rebuild(conn, CFG)
    out = client.post(
        "/api/tools/lookup_knowledge", json={"fen": chess.STARTING_FEN, "parts": ["opening"]}
    ).json()
    assert out["opening"]["in_repertoire"] is True and out["opening"]["repertoire"]["move_san"] == "e4"
