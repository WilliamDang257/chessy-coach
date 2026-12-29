"""Công cụ verify_line: hợp lệ, tên khai cuộc, đánh giá engine, nước sai đầu tiên, độ phổ biến."""

from typing import Any

import chess
import pytest
from fastapi.testclient import TestClient

from backend.engine.stockfish import Line
from backend.goals.metrics import Score
from backend.tests.test_api import client  # noqa: F401  (fixture)
from backend.tests.test_tools import call, ctx_of
from backend.tools import engine_lines

FOOLS = ["f3", "e5", "g4", "Qh4#"]


@pytest.fixture
def engine(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> list[str]:  # noqa: F811
    """Stockfish giả: mọi thế cờ cân bằng, trừ khi Đen có chiếu hết ngay (Trắng vừa đi g4)."""
    ctx = ctx_of(client)
    seen: list[str] = []

    async def analyse(board: chess.Board, **_: Any) -> list[Line]:
        seen.append(board.fen())
        for move in board.legal_moves:
            board.push(move)
            mate = board.is_checkmate()
            board.pop()
            if mate:
                return [Line(score=Score(mate=1), pv=(move,), depth=12)]
        return [Line(score=Score(cp=0), pv=(next(iter(board.legal_moves)),), depth=12)]

    monkeypatch.setattr(ctx, "engine_error", None)
    monkeypatch.setattr(ctx.engine_bg, "analyse", analyse)
    engine_lines._cache.clear()
    yield seen
    engine_lines._cache.clear()


def test_line_with_blunder_and_mate(client: TestClient, engine: list[str]) -> None:  # noqa: F811
    out = call(client, "verify_line", {"moves": ["1.f3", "1...e5", "2. g4", "Qh4#"]})
    assert out["legal"] is True and [m["san"] for m in out["moves"]] == FOOLS
    bad = out["first_bad"]
    assert (bad["ply"], bad["number"], bad["san"], bad["class"]) == (3, "2.", "g4", "blunder")
    assert bad["wp_drop"] == 50.0 and bad["better"]
    assert out["moves"][3]["class"] == "best"
    assert out["final_eval"]["wp"] == 0.0 and out["final_eval"]["game_over"] == "0-1"
    assert len(engine) == 4  # thế cờ cuối đã chiếu hết: không hỏi engine
    assert out["popularity"]["error"]["code"] == "needs_lichess_token"


def test_illegal_move_keeps_legal_prefix(client: TestClient, engine: list[str]) -> None:  # noqa: F811
    out = call(client, "verify_line", {"moves": ["e4", "c6", "d4", "Nd4", "Nc3"]})
    assert out["legal"] is False and out["first_bad"] is None
    assert (
        out["illegal"]["ply"] == 4 and out["illegal"]["number"] == "2..." and out["illegal"]["legal_sample"]
    )
    assert [m["san"] for m in out["moves"]] == ["e4", "c6", "d4"]
    assert out["opening"]["names"][-1] == {"ply": 2, "eco": "B10", "name": "Caro-Kann Defense"} or (
        out["opening"]["names"][-1]["ply"] == 3
    )
    assert out["opening"]["left_theory_ply"] is None and out["final_eval"]["pov"] == "white"
    first = call(client, "verify_line", {"moves": ["e5"]})
    assert first["legal"] is False and first["illegal"]["ply"] == 1 and "moves" not in first


def test_line_from_fen_and_without_engine(client: TestClient) -> None:  # noqa: F811
    fen = "4k3/8/8/8/8/8/4P3/4K3 b - - 0 1"
    out = call(client, "verify_line", {"fen": fen, "moves": ["Kd7", "e4"]})
    assert out["legal"] is True and out["engine"]["error"]["code"] == "engine_unavailable"
    assert out["opening"] == {"names": [], "left_theory_ply": 1} and "first_bad" not in out
    assert call(client, "verify_line", {"fen": "x", "moves": ["e4"]})["error"]["code"] == "invalid_fen"


def test_popularity_stops_when_no_games(
    client: TestClient,  # noqa: F811
    engine: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import backend.tools.verify_line as mod

    replies = [
        {"games": 1000, "moves": [{"san": "e4", "games": 600}]},
        {"games": 600, "moves": [{"san": "e5", "games": 300}]},
        {"games": 0, "moves": []},
    ]

    async def stats(*_: Any, **__: Any) -> dict[str, Any]:
        return replies.pop(0)

    monkeypatch.setattr(mod, "explorer_stats", stats)
    out = call(client, "verify_line", {"moves": ["e4", "a6", "d4", "d5"]})
    assert out["moves"][0]["share"] == 0.6 and out["moves"][1]["share"] is None  # a6: ngoài nước hay gặp
    assert "share" not in out["moves"][2] and out["popularity"] == {"checked_plies": 2, "source": "lichess"}


def test_longest_line_fits_budget(client: TestClient, engine: list[str]) -> None:  # noqa: F811
    moves = ["Nf3", "Nf6", "Ng1", "Ng8"] * 7 + ["Nf3", "Nf6"]
    out = call(client, "verify_line", {"moves": moves})
    assert len(out["moves"]) == 30 and "truncated" not in out
