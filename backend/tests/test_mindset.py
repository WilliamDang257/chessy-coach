"""Quy tắc nhãn tư duy: mỗi quy tắc, độ tin cậy, tắt/hạ mức qua config, thời gian nghĩ."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import chess
import pytest
from pydantic import ValidationError

from backend.core.config import load_config
from backend.engine.analysis import null_move_board
from backend.tactics.mindset import MindsetInput, Threat, label_mistake, think_times

CFG = load_config()
M = CFG.mindset


def mv(uci: str) -> chess.Move:
    return chess.Move.from_uci(uci)


def make(**kw: Any) -> MindsetInput:
    base = MindsetInput(
        board=chess.Board(),
        move=mv("a2a3"),
        best=mv("e2e4"),
        kind="mistake",
        move_class="mistake",
        phase="middlegame",
        missed_tactic=False,
        wp_best=50.0,
        wp_second=48.0,
        refutation_first=None,
        refutation_motifs=(),
        threat=None,
        think_ms=None,
        avg_think_ms=None,
        clock_ms=None,
        low_time_ms=None,
        inaccuracy_streak=0,
    )
    return replace(base, **kw)


def test_nothing_matches() -> None:
    assert label_mistake(make(), M) is None


def test_time_panic_only_for_blunders() -> None:
    r = label_mistake(make(move_class="blunder", kind="blunder", clock_ms=10_000, low_time_ms=60_000), M)
    assert r is not None and r.label == "time_panic" and r.confidence == "high"
    assert label_mistake(make(clock_ms=10_000, low_time_ms=60_000), M) is None  # mistake, không phải blunder
    near = label_mistake(make(move_class="blunder", kind="blunder", clock_ms=55_000, low_time_ms=60_000), M)
    assert near is not None and near.confidence == "medium"  # chỉ vừa dưới ngưỡng


def test_greedy_capture_blunder() -> None:
    board = chess.Board("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
    r = label_mistake(make(board=board, move=mv("e4d5"), move_class="blunder", kind="blunder"), M)
    assert r is not None and r.label == "greedy" and r.confidence == "high"


def test_no_cct_when_best_was_capture() -> None:
    board = chess.Board("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
    inp = make(
        board=board,
        move=mv("e1d1"),
        best=mv("e4d5"),
        kind="missed_tactic",
        move_class="good",
        missed_tactic=True,
    )
    r = label_mistake(inp, M)
    assert r is not None and r.label == "no_cct"
    quiet = make(
        board=board,
        move=mv("e1d1"),
        best=mv("e1f1"),
        kind="missed_tactic",
        move_class="good",
        missed_tactic=True,
    )
    assert label_mistake(quiet, M) is None


def test_no_threat_check_vs_miscalculation() -> None:
    threat = Threat(wp_loss=60.0, move=mv("h5f7"))
    ignored = make(move_class="blunder", kind="blunder", threat=threat, refutation_first=mv("h5f7"))
    r = label_mistake(ignored, M)
    assert r is not None and r.label == "no_threat_check" and r.matched["no_threat_check"] == "high"

    reacted = make(move_class="blunder", kind="blunder", threat=threat, refutation_first=mv("d1d8"))
    r2 = label_mistake(reacted, M)
    assert r2 is not None and r2.label == "miscalculation" and r2.confidence == "medium"

    small = make(
        move_class="blunder", kind="blunder", threat=Threat(10.0, mv("h5f7")), refutation_first=mv("h5f7")
    )
    assert label_mistake(small, M) is None  # bỏ lượt chỉ mất 10 điểm %: không coi là đe dọa


def test_no_blunder_check_from_refutation_motif() -> None:
    r = label_mistake(make(move_class="blunder", kind="blunder", refutation_motifs=("fork",)), M)
    assert r is not None and r.label == "no_blunder_check" and r.confidence == "high"


def test_rushed_in_only_move_position() -> None:
    crit = {"wp_best": 70.0, "wp_second": 40.0, "avg_think_ms": 10_000.0}
    r = label_mistake(make(think_ms=1_000, **crit), M)
    assert r is not None and r.label == "rushed" and r.confidence == "high"
    edge = label_mistake(make(think_ms=3_000, **crit), M)
    assert edge is not None and edge.confidence == "medium"
    assert label_mistake(make(think_ms=8_000, **crit), M) is None  # nghĩ đủ lâu
    assert label_mistake(make(think_ms=1_000, wp_best=50.0, wp_second=45.0, avg_think_ms=10_000.0), M) is None


def test_let_go_when_winning() -> None:
    r = label_mistake(make(wp_best=95.0, wp_second=94.0), M)
    assert r is not None and r.label == "let_go" and r.confidence == "high"
    edge = label_mistake(make(wp_best=81.0, wp_second=80.0), M)
    assert edge is not None and edge.confidence == "medium"


def test_no_plan_needs_streak() -> None:
    inp = make(kind="inaccuracy", move_class="inaccuracy", inaccuracy_streak=3)
    r = label_mistake(inp, M)
    assert r is not None and r.label == "no_plan"
    assert label_mistake(replace(inp, inaccuracy_streak=2), M) is None
    assert label_mistake(replace(inp, phase="endgame"), M) is None


def test_disabled_and_medium_only() -> None:
    inp = make(wp_best=95.0, wp_second=94.0)
    assert label_mistake(inp, M.model_copy(update={"disabled": ["let_go"]})) is None
    r = label_mistake(inp, M.model_copy(update={"medium_only": ["let_go"]}))
    assert r is not None and r.confidence == "medium"


def test_priority_order_from_config() -> None:
    board = chess.Board("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
    inp = make(
        board=board, move=mv("e4d5"), move_class="blunder", kind="blunder", wp_best=95.0, wp_second=90.0
    )
    r = label_mistake(inp, M)
    assert r is not None and r.label == "greedy" and set(r.matched) == {"greedy", "let_go"}
    order = ["let_go", *[n for n in M.priority if n != "let_go"]]
    r2 = label_mistake(inp, M.model_copy(update={"priority": order}))
    assert r2 is not None and r2.label == "let_go"


def test_think_times_from_clocks() -> None:
    # 3+2: Trắng 180s -> 178s (nghĩ 4s), Đen 180s -> 175s (nghĩ 7s), Trắng 178s -> 170s (nghĩ 10s)
    clocks: list[int | None] = [178_000, 175_000, 170_000, None]
    assert think_times(clocks, initial_ms=180_000, increment_ms=2_000) == [4_000, 7_000, 10_000, None]
    assert think_times([5_000], initial_ms=None, increment_ms=0) == [None]


def test_null_move_board() -> None:
    board = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3")
    null = null_move_board(board)
    assert null is not None and null.turn == chess.WHITE
    assert null.is_checkmate() is False and mv("h5f7") in null.legal_moves
    in_check = chess.Board("4k3/8/8/8/8/8/8/4R1K1 b - - 0 1")
    assert null_move_board(in_check) is None


def test_config_rejects_unknown_label(tmp_path: Path) -> None:
    bad = tmp_path / "c.toml"
    bad.write_text('[mindset]\ndisabled = ["lazy"]\n', encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(bad)
