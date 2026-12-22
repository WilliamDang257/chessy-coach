"""Gói dữ liệu ván cho chat AI (GET /games/{id}/chat-pack, backend/coach/chat_pack.py)."""

import json

from fastapi.testclient import TestClient

from backend.coach.rules import chat_pack_instructions
from backend.tests.test_api import LICHESS_GAME, client  # noqa: F401  (fixture)
from backend.tests.test_tools import ctx_of, scholar  # noqa: F401  (fixture)


def test_game_pack_has_instructions_digest_pgn_and_mistakes(scholar: tuple[TestClient, int]) -> None:  # noqa: F811
    c, game_id = scholar
    pack = c.get(f"/api/games/{game_id}/chat-pack", params={"lang": "vi"}).json()
    assert pack["scope"] == "game" and pack["language"] == "vi" and pack["depth"] == "medium"
    assert pack["instructions"] == chat_pack_instructions("vi")
    assert not pack["instructions"].startswith("[rules_version")  # dòng phiên bản không đưa cho AI
    assert "Stockfish" in pack["instructions"]
    assert pack["pgn"].endswith("1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0")
    assert pack["game"]["opening"]["name"] == "Bishop's Opening" and "signals" not in pack["game"]
    assert pack["suggested_questions"][0]["id"] == "overview"

    # Nước sai duy nhất của người dùng: 3... Nf6 (ply 6), kèm FEN trước nước và dữ liệu explain_move.
    assert [m["ply"] for m in pack["moves"]] == [6]
    m = pack["moves"][0]
    assert m["move"]["san"] == "Nf6" and m["class"] == "blunder"
    assert m["fen_before"] == "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3"
    assert m["layers"]["tactical"]["refutation"]["san"] == ["Qxf7#"]
    assert m["presentation"]["template"] == "move_explanation_v1"
    assert "mindset" in m

    en = c.get(f"/api/games/{game_id}/chat-pack", params={"lang": "en", "depth": "short"}).json()
    assert en["instructions"] == chat_pack_instructions("en") and en["depth"] == "short"
    assert en["suggested_questions"][0]["text"] == "Which turning point made me lose this game?"


def test_move_pack_and_prefs(scholar: tuple[TestClient, int]) -> None:  # noqa: F811
    c, game_id = scholar
    ctx = ctx_of(c)
    ctx.conn.execute(
        "INSERT INTO settings (key, value) VALUES ('coach_prefs', ?)",
        (json.dumps({"explain_depth": "deep", "show_mindset": False}),),
    )
    pack = c.get(f"/api/games/{game_id}/chat-pack", params={"ply": 5}).json()
    assert pack["scope"] == "move" and pack["depth"] == "deep"
    assert "suggested_questions" not in pack
    (m,) = pack["moves"]
    assert m["ply"] == 5 and m["by"] == "opponent" and m["move"]["san"] == "Qh5"
    assert "mindset" not in m  # người dùng tắt mục "Tư duy cần có"

    bad = c.get(f"/api/games/{game_id}/chat-pack", params={"ply": 99}).json()
    assert bad["error"]["code"] == "invalid_ply"
    assert c.get("/api/games/9999/chat-pack").status_code == 404


def test_pack_caps_moves_from_config(scholar: tuple[TestClient, int]) -> None:  # noqa: F811
    from backend.coach.chat_pack import pack_plies

    c, game_id = scholar
    ctx = ctx_of(c)
    assert pack_plies(ctx, game_id) == [6]
    ctx.cfg = ctx.cfg.model_copy(update={"digest": ctx.cfg.digest.model_copy(update={"chat_pack_moves": 0})})
    assert pack_plies(ctx, game_id) == []


def test_unanalysed_game_pack_has_no_moves(client: TestClient) -> None:  # noqa: F811
    client.put("/api/settings", json={"lichess_username": "willy"})
    added = client.post("/api/games/import", json={"pgn": LICHESS_GAME}).json()["added"]
    pack = client.get(f"/api/games/{added[0]}/chat-pack").json()
    assert pack["moves"] == [] and "suggested_questions" not in pack
    assert pack["game"]["analysis_status"] != "done" and pack["pgn"].startswith("[White")
