"""Ghi chú nước đi: lưu/sửa/xóa, chỉ nước của người dùng, tổng hợp và nhận định, công cụ của Claude."""

from typing import Any

from fastapi.testclient import TestClient

from backend.profile.move_notes import summary
from backend.tests.test_analysis import CFG
from backend.tests.test_api import client  # noqa: F401  (fixture)
from backend.tests.test_tools import ctx_of, scholar  # noqa: F401  (fixture)

# Scholar's mate, người dùng cầm Đen: nước của người dùng là ply 2, 4, 6 (6...Nf6?? là blunder).


def test_crud_and_validation(scholar: tuple[TestClient, int]) -> None:  # noqa: F811
    c, game_id = scholar
    url = f"/api/games/{game_id}/move-notes"
    saved = c.put(
        f"{url}/6", json={"intent": "development", "confidence": "sure", "text": "  phát triển mã  "}
    )
    assert saved.status_code == 200
    assert saved.json()["text"] == "phát triển mã" and saved.json()["intent"] == "development"

    again = c.put(f"{url}/6", json={"intent": "attack", "text": "đổi ý"}).json()
    assert again["intent"] == "attack" and again["confidence"] is None  # ghi đè cả ghi chú
    assert [n["ply"] for n in c.get(url).json()] == [6]

    assert c.put(f"{url}/5", json={"text": "nước của đối thủ"}).json()["error"]["code"] == "not_user_move"
    assert c.put(f"{url}/99", json={"text": "x"}).json()["error"]["code"] == "not_user_move"
    assert c.put(f"{url}/4", json={}).json()["error"]["code"] == "invalid_params"
    assert c.put(f"{url}/4", json={"intent": "nonsense"}).json()["error"]["code"] == "invalid_request"
    too_long = "x" * (CFG.notes.max_text_chars + 1)
    assert c.put(f"{url}/4", json={"text": too_long}).json()["error"]["code"] == "invalid_params"
    assert (
        c.put("/api/games/9999/move-notes/2", json={"text": "x"}).json()["error"]["code"] == "game_not_found"
    )

    assert c.delete(f"{url}/6").json() == {"deleted": True}
    assert c.delete(f"{url}/6").json() == {"deleted": False}
    assert c.get(url).json() == []


def test_summary_insights_follow_thresholds(scholar: tuple[TestClient, int]) -> None:  # noqa: F811
    c, game_id = scholar
    conn = ctx_of(c).conn
    conn.execute("UPDATE games SET counts_for_metrics = 1 WHERE id = ?", (game_id,))
    for ply in (2, 4, 6):
        c.put(
            f"/api/games/{game_id}/move-notes/{ply}",
            json={"intent": "attack", "confidence": "sure", "text": f"p{ply}"},
        )

    loose = CFG.model_copy(
        update={
            "notes": CFG.notes.model_copy(
                update={"min_notes": 3, "risky_error_rate": 0.3, "overconfident_rate": 0.3}
            )
        }
    )
    data: dict[str, Any] = summary(conn, loose)
    assert data["count"] == 3 and data["by_intent"]["attack"]["n"] == 3
    assert data["by_intent"]["attack"]["error_rate"] == round(1 / 3, 3)  # chỉ 6...Nf6 là blunder
    assert data["style"] == {"shares": {"attack": 1.0}, "dominant": "attack"}
    kinds = {i["kind"] for i in data["insights"]}
    assert kinds == {"risky_intent", "overconfident"}
    risky = next(i for i in data["insights"] if i["kind"] == "risky_intent")
    assert risky["puzzle_themes"] == ["attackingF2F7", "kingsideAttack", "sacrifice"]
    assert [r["ply"] for r in data["recent"]] and {r["text"] for r in data["recent"]} == {"p2", "p4", "p6"}

    strict = summary(conn, CFG)  # mặc định cần 5 ghi chú: chưa nêu nhận định, chưa có lối chơi nổi bật
    assert strict["insights"] == [] and strict["style"]["dominant"] is None

    profile = c.get("/api/profile", params={"platform": "lichess", "time_class": "rapid"}).json()
    assert profile["move_notes"]["count"] == 3


def test_claude_tools_see_user_notes(scholar: tuple[TestClient, int]) -> None:  # noqa: F811
    c, game_id = scholar
    c.put(
        f"/api/games/{game_id}/move-notes/6",
        json={"intent": "development", "confidence": "sure", "text": "mã ra"},
    )
    mistakes = c.post("/api/tools/list_mistakes", json={"game_id": game_id}).json()["mistakes"]
    nf6 = next(m for m in mistakes if m["ply"] == 6)
    assert nf6["user_note"] == {"intent": "development", "confidence": "sure", "text": "mã ra"}
    explained = c.post("/api/tools/explain_move", json={"game_id": game_id, "ply": 6}).json()
    assert explained["user_note"]["text"] == "mã ra"
    assert "user_note" not in c.post("/api/tools/explain_move", json={"game_id": game_id, "ply": 4}).json()
    prof = c.post("/api/tools/get_player_profile", json={}).json()
    assert "move_notes" not in prof or prof["move_notes"]["count"] >= 0
