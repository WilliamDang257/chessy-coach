"""Tool registry (backend/tools): tham số, lỗi chung, ngân sách token, tool_log, các công cụ."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import chess
import pytest
from fastapi.testclient import TestClient

from backend.context import AppContext
from backend.core.config import ToolsConfig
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
        analyse_game(parse_pgn(SCHOLAR), user_color=chess.BLACK, analyse=scholar_fake_engine(),
                     engine_version="fake", cfg=CFG)
    )  # fmt: skip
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
    assert call(client, "get_puzzles", {"themes": ["fork"], "rating_min": 1000, "rating_max": 1200})["error"][
        "code"
    ] == "not_implemented"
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
        {"ply": 6, "number": "3...", "san": "Nf6", "best_san": "g6", "kind": "blunder", "phase": "opening",
         "wp_drop": body["mistakes"][0]["wp_drop"], "motif": "mate",
         "mindset": {"label": "no_threat_check", "confidence": "medium"}}
    ]  # fmt: skip
    assert body["mistakes"][0]["wp_drop"] > 40

    assert call(c, "get_current_view") == {"view": None, "hint": body_hint()}
    board = chess.Board()
    for san in ["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6"]:
        board.push_san(san)
    c.put("/api/view/current", json={"kind": "game", "ref_id": str(game_id), "ply": 6, "fen": board.fen()})
    view = call(c, "get_current_view")
    assert view["game_id"] == game_id and view["fen"] == board.fen()
    assert view["last_move"]["san"] == "Nf6" and view["last_move"]["cls"] == "blunder"
    assert view["last_move"]["user_win_pct"] < 10


def body_hint() -> str:
    return "Nothing open in the app; ask the user to open a game"


def test_set_goal_and_gap(client: TestClient) -> None:  # noqa: F811
    deadline = (datetime.now(UTC).date() + timedelta(days=90)).isoformat()
    goal = call(client, "set_goal", {"target_elo": 1800, "platform": "chesscom", "time_class": "rapid",
                                     "deadline": deadline, "minutes_per_week": 240})  # fmt: skip
    assert goal["goal_id"] and goal["status"] == "active" and goal["next"].startswith("call get_gap_analysis")
    row = ctx_of(client).conn.execute("SELECT created_via FROM goals").fetchone()
    assert row[0] == "claude"
    gap = call(client, "get_gap_analysis", {"goal_id": goal["goal_id"]})
    assert gap["goal_id"] == goal["goal_id"] and "insufficient_data" in gap
    past = call(client, "set_goal", {"target_elo": 1800, "platform": "chesscom", "time_class": "rapid",
                                     "deadline": "2020-01-01", "minutes_per_week": 240})  # fmt: skip
    assert past["error"]["code"] == "invalid_deadline"
