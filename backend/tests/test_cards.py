"""Thẻ ôn FSRS: tạo từ sai lầm/ghi chú phiên/puzzle sai, giữ khi phân tích lại, lịch ôn, API."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.core.config import ReviewConfig
from backend.core.errors import AppError
from backend.profile.cards import answer_card, due_cards, puzzle_card, sync_mistake_cards, week_load
from backend.puzzles.store import import_rows, parse_rows
from backend.tests.test_analysis import CFG
from backend.tests.test_api import client  # noqa: F401  (fixture)
from backend.tests.test_puzzles import PUZZLE_CSV
from backend.tests.test_tools import ctx_of, scholar  # noqa: F401  (fixture)

REVIEW: ReviewConfig = CFG.review.model_copy(update={"enable_fuzzing": False})
NOW = datetime.now(UTC) + timedelta(minutes=1)  # thẻ mới đến hạn ngay lúc tạo


def test_mistake_cards_survive_reanalysis(scholar: tuple[TestClient, int]) -> None:  # noqa: F811
    c, game_id = scholar
    conn = ctx_of(c).conn
    assert sync_mistake_cards(conn, REVIEW) == 1  # fixture ghi phân tích trực tiếp, không qua sự kiện
    assert sync_mistake_cards(conn, REVIEW) == 0  # gọi lại không tạo trùng
    rows = conn.execute("SELECT * FROM review_cards WHERE game_id = ?", (game_id,)).fetchall()
    assert [r["ply"] for r in rows] == [6]
    card = rows[0]
    assert card["kind"] == "mistake" and card["fen"].endswith(" 0 1") and card["mistake_id"] is not None

    # Phân tích lại: mistakes bị ghi lại với id mới; thẻ giữ nguyên id và nối lại mistake_id.
    cols = "game_id, ply, phase, eco, motif, kind, mindset, mindset_confidence, comment"
    conn.execute(
        f"CREATE TEMP TABLE m_copy AS SELECT id + 100 AS id, {cols} FROM mistakes WHERE game_id = ?",
        (game_id,),
    )
    conn.execute("DELETE FROM mistakes WHERE game_id = ?", (game_id,))
    conn.execute(f"INSERT INTO mistakes (id, {cols}) SELECT id, {cols} FROM m_copy")
    assert (
        conn.execute("SELECT mistake_id FROM review_cards WHERE id = ?", (card["id"],)).fetchone()[0] is None
    )
    assert sync_mistake_cards(conn, REVIEW, game_id=game_id) == 0
    relinked = conn.execute("SELECT mistake_id FROM review_cards WHERE id = ?", (card["id"],)).fetchone()[0]
    assert relinked == card["mistake_id"] + 100


def test_review_schedule_and_log(scholar: tuple[TestClient, int]) -> None:  # noqa: F811
    c, _ = scholar
    conn = ctx_of(c).conn
    sync_mistake_cards(conn, REVIEW)
    due = due_cards(conn, REVIEW, limit=10, now=NOW)
    assert due["due_count"] == 1 and due["total"] == 1
    card = due["cards"][0]
    assert card["game"]["played_san"] == "Nf6" and card["game"]["mistake_kind"] == "blunder"
    assert card["to_move"] == "black" and len(card["answer"]) == 1 and card["answer_san"]

    wrong = answer_card(conn, REVIEW, card["id"], correct=False, now=NOW)
    assert wrong["rating"] == "again"
    assert datetime.fromisoformat(wrong["due"]) - NOW < timedelta(hours=1)  # học lại trong vài phút
    later = NOW + timedelta(hours=1)
    good = answer_card(conn, REVIEW, card["id"], correct=True, seconds=8, now=later)
    assert good["rating"] == "good"
    assert due_cards(conn, REVIEW, limit=10, now=later)["due_count"] == 0
    log = conn.execute("SELECT rating, correct FROM card_reviews ORDER BY id").fetchall()
    assert [tuple(r) for r in log] == [(1, 0), (3, 1)]
    with pytest.raises(AppError, match="rating"):
        answer_card(conn, REVIEW, card["id"], correct=True, rating="again", now=later)
    with pytest.raises(AppError):
        answer_card(conn, REVIEW, 999, correct=True)


def test_session_note_and_app_button_create_cards(scholar: tuple[TestClient, int]) -> None:  # noqa: F811
    c, game_id = scholar
    note = c.post(
        "/api/tools/save_session_note",
        json={
            "game_id": game_id,
            "summary": "Thua nhanh",
            "lessons": ["Kiểm tra f7"],
            "review_plies": [5, 6],
        },
    ).json()
    assert note["cards_created"] == [6] and note["cards_skipped"] == [5]  # ply 5 là nước của đối thủ
    card_id = c.post("/api/training/cards", json={"game_id": game_id, "ply": 6}).json()["card_id"]
    assert ctx_of(c).conn.execute("SELECT COUNT(*) FROM review_cards").fetchone()[0] == 1
    assert c.post("/api/training/cards", json={"game_id": game_id, "ply": 5}).json()["error"]["code"] == (
        "invalid_ply"
    )
    assert c.delete(f"/api/training/{card_id}").json()["suspended"] is True
    assert c.get("/api/training/due").json()["total"] == 0


def test_failed_puzzle_goes_to_review_and_updates_rating(client: TestClient) -> None:  # noqa: F811
    conn = ctx_of(client).conn
    import_rows(conn, parse_rows(PUZZLE_CSV.splitlines()), batch_size=10, source="t")
    res = client.post("/api/puzzles/00001/attempt", json={"solved": False}).json()
    card_id = res["card_id"]
    assert card_id is not None
    assert puzzle_card(conn, "00001") == card_id  # không tạo trùng
    solved = client.post("/api/puzzles/00002/attempt", json={"solved": True}).json()
    assert solved["card_id"] is None

    due: dict[str, Any] = client.get("/api/training/due", params={"kind": "puzzle"}).json()
    card = due["cards"][0]
    assert card["answer_san"] == ["Rd8#"] and card["puzzle"]["themes"][0] == "backRankMate"
    ans = client.post(f"/api/training/{card_id}/answer", json={"correct": True, "seconds": 5}).json()
    assert ans["rating"] == "good" and {r["group"] for r in ans["ratings"]} >= {"overall", "mate"}
    src = conn.execute("SELECT source FROM puzzle_attempts ORDER BY id DESC LIMIT 1").fetchone()[0]
    assert src == "review"


def test_new_cards_are_rationed_worst_first(client: TestClient) -> None:  # noqa: F811
    """474 thẻ dồn một lúc từng nuốt hết quỹ tuần: thẻ mới phải ra theo hạn mức ngày, blunder nặng trước."""
    conn = ctx_of(client).conn
    cfg = REVIEW.model_copy(update={"new_per_day": 2})
    conn.execute(
        "INSERT INTO games (id, platform, source, pgn, played_at, time_class, color, result, created_at)"
        " VALUES (1, 'lichess', 'import', 'x', '2026-12-01', 'blitz', 'white', 'loss', '2026-12-01')"
    )
    fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -"
    for ply, kind, drop in ((1, "mistake", 15), (3, "blunder", 25), (5, "blunder", 60), (7, "mistake", 19)):
        conn.execute(
            "INSERT INTO move_analysis (game_id, ply, is_user_move, phase, epd_before, move_uci, best_uci,"
            " wp_best, wp_played, wp_drop, class, engine_version, depth)"
            " VALUES (1, ?, 1, 'opening', ?, 'a2a3', 'e2e4', 90, ?, ?, ?, 'x', 16)",
            (ply, fen, 90 - drop, drop, kind),
        )
        conn.execute(
            "INSERT INTO mistakes (game_id, ply, phase, kind) VALUES (1, ?, 'opening', ?)", (ply, kind)
        )
    assert sync_mistake_cards(conn, cfg) == 4

    def plies(now: datetime) -> list[int]:
        return [c["game"]["ply"] for c in due_cards(conn, cfg, limit=20, now=now)["cards"]]

    first = due_cards(conn, cfg, limit=20, now=NOW)
    assert plies(NOW) == [5, 3] and first["due_count"] == 2 and first["new_waiting"] == 2
    assert first["total"] == 4 and first["next_due"] is not None  # ngày mai có lượt thẻ mới
    # Người dùng tự thêm nước của ván: thẻ đó lên đầu hàng.
    client.post("/api/training/cards", json={"game_id": 1, "ply": 1})
    assert plies(NOW) == [1, 5]

    for card in due_cards(conn, cfg, limit=20, now=NOW)["cards"]:
        answer_card(conn, cfg, card["id"], correct=True, rating="easy", now=NOW)
    done = due_cards(conn, cfg, limit=20, now=NOW)
    assert done["due_count"] == 0 and done["new_waiting"] == 2  # hết hạn mức hôm nay
    assert plies(NOW + timedelta(days=1))[-2:] == [3, 7]
    assert week_load(conn, cfg, "2000-01-01T00:00:00Z") == 0
    assert week_load(conn, cfg, "2100-01-01T00:00:00Z") == 4
