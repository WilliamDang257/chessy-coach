"""Tool registry (backend/tools): tham số, lỗi chung, ngân sách token, tool_log, các công cụ."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import chess
import pytest
from fastapi.testclient import TestClient

from backend.coach.questions import candidates, suggested_questions
from backend.context import AppContext
from backend.core.config import ToolsConfig
from backend.db.database import open_database
from backend.engine.analysis import analyse_game, parse_pgn
from backend.engine.store import save_analysis
from backend.tests.test_analysis import CFG, SCHOLAR, scholar_fake_engine
from backend.tests.test_api import client  # noqa: F401  (fixture)
from backend.tools.catalog import build_tools
from backend.tools.game_facts import move_number
from backend.tools.registry import estimate_tokens, fit_budget


def ctx_of(c: TestClient) -> AppContext:
    ctx: AppContext = c.app.state.ctx  # type: ignore[attr-defined]
    return ctx


@pytest.fixture
def scholar(client: TestClient) -> Iterator[tuple[TestClient, int]]:  # noqa: F811
    """Ván Scholar's mate (người dùng cầm Đen) đã phân tích bằng engine giả."""
    import asyncio

    ctx = ctx_of(client)
    ctx.conn.execute(
        "INSERT INTO games (platform, source, pgn, played_at, time_class, color, result, termination, eco,"
        " opening_name, left_theory_ply, created_at)"
        " VALUES ('lichess', 'import', ?, '2026-12-01T10:00:00Z', 'rapid', 'black', 'loss', 'checkmate',"
        " 'C23', 'Bishop''s Opening', 3, '2026-12-01T10:00:00Z')",
        ('[TimeControl "600"]\n\n' + SCHOLAR,),
    )
    game_id = int(ctx.conn.execute("SELECT MAX(id) FROM games").fetchone()[0])
    result = asyncio.run(
        analyse_game(
            parse_pgn(SCHOLAR),
            user_color=chess.BLACK,
            analyse=scholar_fake_engine(),
            engine_version="fake",
            cfg=CFG,
        )
    )
    save_analysis(ctx.conn, game_id, result)
    yield client, game_id


def call(c: TestClient, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    resp = c.post(f"/api/tools/{name}", json=args or {})
    assert resp.status_code == 200
    body: dict[str, Any] = resp.json()
    return body


def test_catalog_has_17_tools_with_compact_schemas(client: TestClient) -> None:  # noqa: F811
    tools = client.get("/api/tools").json()["tools"]
    assert len(tools) == 17
    names = {t["name"] for t in tools}
    assert {"get_game", "explain_move", "save_session_note", "lookup_knowledge"} <= names
    for t in tools:
        assert len(t["description"]) <= 140
        assert "title" not in str(t["input_schema"].get("properties", {}))
    explain = next(t for t in tools if t["name"] == "explain_move")
    assert set(explain["input_schema"]["properties"]) == {"game_id", "ply", "fen", "move", "depth"}


def test_errors_use_common_format_and_are_logged(client: TestClient) -> None:  # noqa: F811
    assert call(client, "nope")["error"]["code"] == "unknown_tool"
    bad = call(client, "list_mistakes", {"game_id": "x", "extra": 1})["error"]
    assert bad["code"] == "invalid_params" and len(bad["details"]["errors"]) == 2
    assert call(client, "list_mistakes", {"game_id": 999})["error"]["code"] == "game_not_found"
    assert (
        call(client, "get_puzzles", {"themes": ["fork"], "rating_min": 1000, "rating_max": 1200})["error"][
            "code"
        ]
        == "not_implemented"
    )
    both = call(client, "get_engine_lines", {"fen": chess.STARTING_FEN, "game_id": 1, "ply": 1})["error"]
    assert both["code"] == "invalid_params"
    rows = ctx_of(client).conn.execute("SELECT tool, caller, error_code FROM tool_log ORDER BY id").fetchall()
    assert [tuple(r) for r in rows][:3] == [
        ("nope", "mcp", "unknown_tool"),
        ("list_mistakes", "mcp", "invalid_params"),
        ("list_mistakes", "mcp", "game_not_found"),
    ]


def test_fit_budget_drops_tail_of_longest_list() -> None:
    result = {"a": list(range(200)), "b": ["x"] * 3, "name": "keep"}
    out, cut = fit_budget(result, budget=50, chars_per_token=4)
    assert cut and out["truncated"] is True and out["name"] == "keep"
    assert out["a"] == list(range(len(out["a"]))) and len(out["a"]) < 200  # giữ phần đầu
    assert estimate_tokens(out, 4) <= 50
    same, cut2 = fit_budget({"a": [1]}, budget=50, chars_per_token=4)
    assert same == {"a": [1]} and not cut2


def test_every_tool_has_a_budget() -> None:
    cfg: ToolsConfig = CFG.tools
    assert set(cfg.budgets) <= {t.name for t in build_tools()}
    assert all(cfg.budget(t.name) > 0 for t in build_tools())


def test_move_number() -> None:
    assert move_number(1) == "1." and move_number(2) == "1..." and move_number(24) == "12..."


def test_list_mistakes_and_current_view(scholar: tuple[TestClient, int]) -> None:
    c, game_id = scholar
    body = call(c, "list_mistakes", {"game_id": game_id})
    assert body["mistakes"] == [
        {
            "ply": 6,
            "number": "3...",
            "san": "Nf6",
            "best_san": "g6",
            "kind": "blunder",
            "phase": "opening",
            "wp_drop": body["mistakes"][0]["wp_drop"],
            "motif": "mate",
            "mindset": {"label": "no_threat_check", "confidence": "medium"},
        }
    ]
    assert body["mistakes"][0]["wp_drop"] > 40

    assert call(c, "get_current_view") == {"view": None, "hint": body_hint()}
    board = chess.Board()
    for san in ["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6"]:
        board.push_san(san)
    c.put("/api/view/current", json={"kind": "game", "ref_id": str(game_id), "ply": 6, "fen": board.fen()})
    view = call(c, "get_current_view")
    assert view["game_id"] == game_id and view["fen"] == board.fen()
    assert view["last_move"]["san"] == "Nf6" and view["last_move"]["class"] == "blunder"
    assert view["last_move"]["user_win_pct"] < 10


def body_hint() -> str:
    return "Nothing open in the app; ask the user to open a game"


def test_set_goal_and_gap(client: TestClient) -> None:  # noqa: F811
    deadline = (datetime.now(UTC).date() + timedelta(days=90)).isoformat()
    goal = call(
        client,
        "set_goal",
        {
            "target_elo": 1800,
            "platform": "chesscom",
            "time_class": "rapid",
            "deadline": deadline,
            "minutes_per_week": 240,
        },
    )
    assert goal["goal_id"] and goal["status"] == "active" and goal["next"].startswith("call get_gap_analysis")
    row = ctx_of(client).conn.execute("SELECT created_via FROM goals").fetchone()
    assert row[0] == "claude"
    gap = call(client, "get_gap_analysis", {"goal_id": goal["goal_id"]})
    assert gap["goal_id"] == goal["goal_id"] and "insufficient_data" in gap
    past = call(
        client,
        "set_goal",
        {
            "target_elo": 1800,
            "platform": "chesscom",
            "time_class": "rapid",
            "deadline": "2020-01-01",
            "minutes_per_week": 240,
        },
    )
    assert past["error"]["code"] == "invalid_deadline"


def test_get_game_digest_and_questions(scholar: tuple[TestClient, int]) -> None:
    c, game_id = scholar
    g = call(c, "get_game", {"game_id": game_id})
    assert g["opening"] == {"eco": "C23", "name": "Bishop's Opening", "left_theory_at_ply": 3}
    assert g["players"]["user"]["elo"] is None and g["result"] == "loss" and g["plies"] == 7
    assert [t["ply"] for t in g["turning_points"]] == [6]
    tp = g["turning_points"][0]
    assert (tp["by"], tp["san"], tp["best_san"], tp["class"]) == ("user", "Nf6", "g6", "blunder")
    assert tp["motif"] == "mate"
    assert g["eval_curve"][-1] == [7, -CFG.digest.curve_cap_cp]  # bị chiếu hết: góc nhìn người dùng
    assert g["weakest_phase"] == "opening" and "signals" not in g
    ids = [q["id"] for q in g["suggested_questions"]]
    assert ids == ["overview", "mistake:6", "opening:3", "training"]
    assert g["suggested_questions"][0]["text"] == "Ván này tôi thua vì điểm bước ngoặt nào?"
    assert g["suggested_questions"][1]["text"].startswith("Vì sao Nf6 ở nước 3... là sai, và g6")

    ctx = ctx_of(c)
    assert ctx.conn.execute("SELECT COUNT(*) FROM game_digests").fetchone()[0] == 1  # đã lưu
    ctx.conn.execute(
        "INSERT INTO session_notes (game_id, created_at, summary, lessons, review_plies, asked_questions,"
        " mindset_updates, source)"
        " VALUES (?, '2026-12-02', 's', '[]', '[]', '[\"mistake:6\"]', '[]', 'claude')",
        (game_id,),
    )
    en = c.get(f"/api/games/{game_id}/digest", params={"lang": "en"}).json()
    assert [q["id"] for q in en["suggested_questions"]] == ["overview", "opening:3", "training"]
    assert en["suggested_questions"][0]["text"] == "Which turning point made me lose this game?"

    full = call(c, "get_game", {"game_id": game_id, "full": True})
    assert full["pgn"].endswith("1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0")


def test_question_conditions(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "q.db")
    conn.execute(
        "INSERT INTO games (id, platform, source, pgn, played_at, time_class, color, result, created_at)"
        " VALUES (2, 'local', 'import', '', '2026-01-01', 'rapid', 'white', 'win', '2026-01-01')"
    )
    conn.execute(
        "INSERT INTO mistakes (game_id, ply, phase, kind, motif)"
        " VALUES (2, 9, 'middlegame', 'blunder', 'fork')"
    )
    digest = {
        "game_id": 1,
        "result": "draw",
        "analysis_status": "done",
        "weakest_phase": "middlegame",
        "opening": {"name": "Italian Game", "left_theory_at_ply": 30},  # rời lý thuyết muộn: không hỏi
        "user_best_position": {"ply": 51, "number": "26.", "user_win_pct": 91.0},
        "signals": {
            "worst_mistake": {"ply": 40, "number": "20...", "san": "Rd8", "best_san": "Re8"},
            "missed_tactic": {"ply": 30, "number": "15..."},
            "lost_on_time": True,
            "user_motifs": ["fork", "pin"],
        },
    }
    ids = [q["id"] for q in suggested_questions(conn, CFG, digest, "en")]
    # tối đa questions_max: tổng quan + 4 câu theo ưu tiên + luyện tập
    assert ids == ["overview", "mistake:40", "missed:30", "middlegame", "endgame:51", "training"]
    assert [c[0] for c in candidates(conn, CFG, digest)][-2:] == ["time", "repeat:fork"]
    assert suggested_questions(conn, CFG, {**digest, "analysis_status": "pending"}, "vi") == []


def test_explain_move_mistake_follows_template(scholar: tuple[TestClient, int]) -> None:
    c, game_id = scholar
    r = call(c, "explain_move", {"game_id": game_id, "ply": 6, "depth": "medium"})
    assert r["move"] == {"san": "Nf6", "uci": "g8f6", "number": "3..."}
    assert r["by"] == "user" and r["class"] == "blunder" and r["phase"] == "opening"
    assert r["wp_before"] > 40 and r["wp_after"] < 5
    p = r["presentation"]
    assert p["template"] == "move_explanation_v1" and p["variant"] == "mistake"
    # Nf6 không đổi đặc trưng thế cờ nào đủ ngưỡng: mục 6 (thế cờ) không có dữ liệu nên bị bỏ
    assert p["sections"] == [0, 1, 2, 3, 4, 7, 9, 10, 11]
    assert r["layers"]["tactical"]["refutation"] == {"san": ["Qxf7#"], "motifs": ["mate", "mateIn1"]}
    assert r["best_lines"][0]["san"] == ["g6"]
    assert set(r["layers"]) == {"direct", "tactical", "plan"}  # mục 8 (nguyên tắc) chỉ ở deep
    assert {"idea": "castle"} in r["layers"]["plan"]  # biến giả chỉ có g6: kế hoạch từ đặc trưng thế cờ
    m = r["mindset"]
    assert m["label"] == "no_threat_check" and m["confidence"] == "medium" and m["ask_first"] is True
    assert m["phrasing"].startswith("Có thể bạn") and m["evidence"] == {"threat_line": ["Qxf7#"]}
    assert r["training"]["retry_ply"] == 6
    assert r["source"]["engine"] == "fake"

    deep = call(c, "explain_move", {"game_id": game_id, "ply": 6, "depth": "deep"})
    assert deep["presentation"]["sections"][-1] == 11 and 8 in deep["presentation"]["sections"]
    assert {p["id"] for p in deep["layers"]["principle"]} & {"king_safety_first", "ask_what_opponent_wants"}
    assert "best_direct" in deep["layers"]["comparison"]
    short = call(c, "explain_move", {"game_id": game_id, "ply": 6, "depth": "short"})
    assert short["presentation"]["sections"] == [0, 1, 3, 4, 9, 10, 11]
    assert "direct" not in short["layers"] and "plan" not in short["layers"]


def test_explain_move_opponent_and_theory_variants(scholar: tuple[TestClient, int]) -> None:
    c, game_id = scholar
    opp = call(c, "explain_move", {"game_id": game_id, "ply": 5})  # 3.Qh5 của đối thủ
    assert opp["by"] == "opponent" and opp["presentation"]["variant"] == "opponent"
    assert set(opp["presentation"]["sections"]) <= {0, 2, 3, 4, 9}
    assert opp["best_lines"][0]["san"] == ["g6"]  # cách chống tốt nhất cho người dùng
    assert opp["mindset"]["for"] == "opponent_move"
    theory = call(c, "explain_move", {"game_id": game_id, "ply": 2})  # 1...e5, còn trong lý thuyết
    assert theory["presentation"]["variant"] == "theory" and theory["opening"]["eco"].startswith("C")
    assert set(theory["presentation"]["sections"]) <= {0, 1, 6, 7}
    assert call(c, "explain_move", {"game_id": game_id, "ply": 99})["error"]["code"] == "invalid_ply"
    assert call(c, "explain_move", {"fen": chess.STARTING_FEN})["error"]["code"] == "invalid_params"


def test_explain_move_from_fen_uses_engine(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    from backend.engine.stockfish import Line
    from backend.goals.metrics import Score
    from backend.tools import engine_lines

    ctx = ctx_of(client)
    assert call(client, "explain_move", {"fen": chess.STARTING_FEN, "move": "e4"})["error"]["code"] == (
        "engine_unavailable"
    )
    engine_lines._cache.clear()
    fen = "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3"  # trước 3...Nf6??

    async def fake(board: chess.Board, *, depth: int, multipv: int, **_: Any) -> list[Line]:
        if board.fen() == fen:
            return [Line(Score(cp=-30), (chess.Move.from_uci("g7g6"), chess.Move.from_uci("h5f3")), 20)]
        return [Line(Score(mate=1), (chess.Move.from_uci("h5f7"),), 20)]  # sau Nf6: Qxf7#

    monkeypatch.setattr(ctx, "engine_error", None)
    monkeypatch.setattr(ctx.engine_bg, "analyse", fake)
    r = call(client, "explain_move", {"fen": fen, "move": "Nf6", "depth": "medium"})
    assert r["class"] == "blunder" and r["presentation"]["variant"] == "mistake"
    assert r["move"]["number"] == "3..."
    assert r["layers"]["tactical"]["refutation"]["san"] == ["Qxf7#"]
    assert r["best_lines"][0]["san"] == ["g6", "Qf3"]
    assert 9 not in r["presentation"]["sections"]  # không có nhãn tư duy khi chỉ có FEN
    good = call(client, "explain_move", {"fen": fen, "move": "g6"})
    assert good["class"] == "best" and good["presentation"]["variant"] == "good"
    engine_lines._cache.clear()


def test_plan_facts_from_line_and_features() -> None:
    from backend.tactics.plan import plan_facts, principle_facts

    board = chess.Board("r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/3P1N2/PPP2PPP/RNBQK2R w KQkq - 1 5")
    pv = [chess.Move.from_uci(u) for u in ("e1g1", "d7d6", "c2c3", "a7a6", "b2b4")]
    plan = plan_facts(board, chess.WHITE, pv, endgame=False)
    assert plan[:3] == [
        {"piece": "Ke1", "target": "g1"},
        {"piece": "Pc2", "target": "c3"},
        {"piece": "Pb2", "target": "b4"},
    ]
    assert {"idea": "castle"} in plan
    principles = principle_facts(
        variant="mistake",
        motifs=["fork"],
        direct=[{"type": "leaves_hanging"}],
        positional=[],
        mindset="no_blunder_check",
    )
    assert principles == [
        {"id": "watch_double_attacks", "puzzle_themes": ["fork", "doubleCheck"]},
        {"id": "check_hanging_pieces", "puzzle_themes": ["hangingPiece"]},
    ]


def test_save_session_note_validates_and_updates(scholar: tuple[TestClient, int]) -> None:
    c, game_id = scholar
    base = {"game_id": game_id, "summary": "Thua vì Nf6", "lessons": ["Hỏi đối thủ muốn gì"]}
    assert call(c, "save_session_note", {**base, "review_plies": [99]})["error"]["code"] == "invalid_ply"
    bad = call(
        c, "save_session_note", {**base, "mindset_updates": [{"ply": 6, "verdict": "relabel", "label": "x"}]}
    )
    assert bad["error"]["code"] == "invalid_label"
    nm = call(c, "save_session_note", {**base, "mindset_updates": [{"ply": 5, "verdict": "confirm"}]})
    assert nm["error"]["code"] == "mistake_not_found"
    ok = call(
        c,
        "save_session_note",
        {
            **base,
            "review_plies": [6, 6],
            "asked_questions": ["mistake:6"],
            "mindset_updates": [
                {
                    "ply": 6,
                    "verdict": "relabel",
                    "label": "no_blunder_check",
                    "note": "Tôi thấy Qh5 nhưng quên f7",
                }
            ],
        },
    )
    assert ok["note_id"] and ok["review_plies"] == [6] and ok["cards_created"] is False
    m = (
        ctx_of(c)
        .conn.execute("SELECT mindset_feedback, mindset_user_label FROM mistakes WHERE ply = 6")
        .fetchone()
    )
    assert tuple(m) == ("relabel", "no_blunder_check")
    ids = [q["id"] for q in call(c, "get_game", {"game_id": game_id})["suggested_questions"]]
    assert "mistake:6" not in ids
    notes = c.get(f"/api/games/{game_id}/notes").json()
    assert len(notes) == 1 and notes[0]["lessons"] == ["Hỏi đối thủ muốn gì"]
    assert notes[0]["review_plies"] == [6]
    assert c.get("/api/games/999999/notes").json()["error"]["code"] == "game_not_found"


def test_engine_lines_detect_motifs_lookup(scholar: tuple[TestClient, int]) -> None:
    c, game_id = scholar
    lines = call(c, "get_engine_lines", {"game_id": game_id, "ply": 6, "n": 1, "move": "g6"})
    assert lines["source"]["stored"] is True and lines["pov"] == "user"
    assert lines["lines"][0]["san"] == ["g6"] and lines["move"]["class"] == "best"
    assert call(c, "get_engine_lines", {"game_id": game_id, "ply": 6, "n": 3})["error"]["code"] == (
        "engine_unavailable"  # không đủ biến đã lưu: phải chạy engine (test không có Stockfish)
    )
    fen = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4"
    motifs = call(c, "detect_motifs", {"fen": fen, "line": ["Qxf7#"]})
    assert "mate" in motifs["motifs"] and motifs["line_san"] == ["Qxf7#"]
    assert motifs["first_move"][0]["type"] == "checkmate"
    assert call(c, "detect_motifs", {"fen": fen, "line": ["Qxf8"]})["error"]["code"] == "illegal_move"

    board = chess.Board()
    board.push_san("e4")
    board.push_san("e5")
    k = call(c, "lookup_knowledge", {"fen": board.fen(), "parts": ["opening", "stats", "books"]})
    assert k["opening"]["in_book"] is True and k["opening"]["name"] == "King's Pawn Game"
    assert k["stats"]["error"]["code"] == "needs_lichess_token"
    assert k["books"]["error"]["code"] == "not_implemented"
    assert call(c, "lookup_knowledge", {"parts": ["opening"]})["error"]["code"] == "fen_required"


def test_explorer_stats_cached(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    import httpx

    ctx = ctx_of(client)
    ctx.secrets.set("lichess_token", "tok")
    calls: list[httpx.QueryParams] = []

    async def fake_get(
        url: str, *, params: dict[str, str], headers: dict[str, str], timeout: float
    ) -> httpx.Response:
        calls.append(httpx.QueryParams(params))
        assert headers["Authorization"] == "Bearer tok"
        body = {
            "white": 60,
            "draws": 10,
            "black": 30,
            "moves": [{"san": "Nf3", "white": 50, "draws": 5, "black": 25}],
        }
        return httpx.Response(200, json=body)

    monkeypatch.setattr(ctx.http, "get", fake_get)
    args = {"fen": chess.STARTING_FEN, "parts": ["stats"], "elo_band": "1400-1600"}
    stats = call(client, "lookup_knowledge", args)["stats"]
    assert stats["games"] == 100 and stats["white"] == 0.6 and stats["rating_band"] == "1400-1600"
    assert stats["moves"] == [{"san": "Nf3", "games": 80, "white": 0.62, "draw": 0.06, "black": 0.31}]
    assert calls[0]["ratings"] == "1400" and calls[0]["speeds"] == "rapid,classical"
    call(client, "lookup_knowledge", args)
    assert len(calls) == 1  # lần hai lấy từ cache


def test_player_profile_and_compare_with_past(scholar: tuple[TestClient, int]) -> None:
    c, game_id = scholar
    ctx = ctx_of(c)
    ctx.conn.execute(
        "INSERT INTO games (platform, source, pgn, played_at, time_class, color, result, opening_name,"
        " created_at)"
        " VALUES ('lichess', 'import', '', '2026-11-01T10:00:00Z', 'rapid', 'black', 'loss',"
        " 'Bishop''s Opening: Berlin Defense', '2026-11-01')"
    )
    old = int(ctx.conn.execute("SELECT MAX(id) FROM games").fetchone()[0])
    ctx.conn.execute(
        "INSERT INTO mistakes (game_id, ply, phase, kind, motif)"
        " VALUES (?, 12, 'opening', 'blunder', 'mate')",
        (old,),
    )
    ctx.conn.execute("INSERT INTO rating_history VALUES ('chesscom', 'rapid', '2026-10-01', 1700)")
    ctx.conn.execute("INSERT INTO rating_history VALUES ('chesscom', 'rapid', '2026-11-20', 1720)")
    past = call(c, "compare_with_past", {"game_id": game_id})
    assert past["same_opening"]["games"] == 1 and past["same_opening"]["score"] == 0.0
    assert past["same_opening"]["recent"][0]["game_id"] == old
    assert past["repeated_motifs"] == [
        {"motif": "mate", "times_before": 1, "examples": [{"game_id": old, "ply": 12, "number": "6..."}]}
    ]
    prof = call(c, "get_player_profile")
    assert prof["rules_version"] == 2
    assert prof["coach_prefs"] == {
        "explain_depth": "medium",
        "show_mindset": True,
        "training_style": "deep",
        "tone": "direct",
        "language": "vi",
    }
    assert prof["ratings"] == [
        {
            "platform": "chesscom",
            "time_class": "rapid",
            "current": 1720,
            "peak": 1720,
            "last_months": [["2026-10", 1700], ["2026-11", 1720]],
        }
    ]
    assert prof["frequent_mistake_motifs"][0] == {"motif": "mate", "count": 2}
    assert prof["worst_openings"] == []  # cần ít nhất 3 ván cùng họ khai cuộc


def test_rules_files_match_docs_and_share_version(client: TestClient) -> None:  # noqa: F811
    from backend.coach.rules import RULES_DIR, file_version, prompts

    docs = (Path(__file__).resolve().parents[2] / "docs" / "coach-rules.md").read_text(encoding="utf-8")
    lines = docs.split("\n")
    i11 = next(k for k, line in enumerate(lines) if line.startswith("11. Bản rút gọn"))
    i12 = next(k for k, line in enumerate(lines) if line.startswith("12. Một bộ quy tắc"))
    section = "\n".join(lines[i11 + 2 : i12]).strip()
    vi = (RULES_DIR / "project_instructions.vi.md").read_text(encoding="utf-8").strip()
    assert vi == section, "project_instructions.vi.md phải khớp mục 11 của docs/coach-rules.md"
    versions = {file_version(p.read_text(encoding="utf-8")) for p in RULES_DIR.glob("*.md")}
    assert len(versions) == 1
    assert set(prompts("vi")) == set(prompts("en"))

    body = client.get("/api/coach/rules", params={"lang": "en"}).json()
    assert body["rules_version"] in versions and body["project_instructions"].startswith("[rules_version:")
    assert body["coach_rules_language"] == "vi"  # bản đầy đủ tiếng Anh làm cùng M12
    mcp = body["mcp_server"]  # chạy từ mã nguồn, dữ liệu ở tmp: python -m mcp_server kèm CHESSCOACH_DATA_DIR
    assert mcp["args"] == ["-m", "mcp_server"] and "CHESSCOACH_DATA_DIR" in mcp["env"]
    listing = client.get("/api/tools").json()
    assert {p["name"] for p in listing["prompts"]} >= {"analyse_game", "end_session", "weekly_review"}
    assert listing["rules_version"] in versions and "get_current_view" in listing["instructions"]
