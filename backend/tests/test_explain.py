"""explain_move: tầng theo độ sâu, biến phạt/biến tốt nhất kèm motif, motif chính của sai lầm."""

import chess
import pytest

from backend.tactics.explain import explain_move, primary_motif, tactical_annotation

# 1. e4 e5 2. Qh5 Nc6 3. Bc4 — Đen đi 3...Nf6?? để Qxf7#; tốt nhất 3...g6 (hoặc Qe7)
BEFORE_NF6 = "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3"


def mv(u: str) -> chess.Move:
    return chess.Move.from_uci(u)


@pytest.fixture
def annotation() -> dict:  # type: ignore[type-arg]
    board = chess.Board(BEFORE_NF6)
    return tactical_annotation(
        board,
        mv("g8f6"),
        best_pv=[mv("g7g6"), mv("h5f3"), mv("g8f6")],
        refutation_pv=[mv("h5f7")],
        max_plies=6,
    )


def test_annotation_has_refutation_mate(annotation) -> None:  # type: ignore[no-untyped-def]
    assert annotation["refutation"] == {
        "pv_uci": ["h5f7"],
        "pv_san": ["Qxf7#"],
        "motifs": ["mate", "mateIn1"],
    }
    assert annotation["best"]["pv_san"] == ["g6", "Qf3", "Nf6"]
    assert primary_motif(annotation, "blunder") == "mate"


def test_no_refutation_when_best_move_played() -> None:
    board = chess.Board(BEFORE_NF6)
    ann = tactical_annotation(
        board, mv("g7g6"), best_pv=[mv("g7g6")], refutation_pv=[mv("h5f3")], max_plies=6
    )
    assert ann["refutation"] is None


def test_primary_motif_prefers_best_line_for_missed_tactic() -> None:
    ann = {"best": {"motifs": ["fork"]}, "refutation": {"motifs": ["pin"]}}
    assert primary_motif(ann, "missed_tactic") == "fork"
    assert primary_motif(ann, "mistake") == "pin"
    assert primary_motif({"best": {"motifs": ["mateIn2"]}, "refutation": None}, "blunder") is None
    assert primary_motif(None, "blunder") is None


@pytest.mark.parametrize(
    ("depth", "layers"),
    [
        ("short", {"direct", "tactical"}),
        ("medium", {"direct", "tactical", "positional", "plan"}),
        ("deep", {"direct", "direct_best", "tactical", "positional", "positional_best", "plan", "principle"}),
    ],
)
def test_layers_by_depth(annotation, depth: str, layers: set[str]) -> None:  # type: ignore[no-untyped-def]
    result = explain_move(
        chess.Board(BEFORE_NF6), mv("g8f6"), annotation=annotation, depth=depth, mobility_delta=5
    )  # type: ignore[arg-type]
    assert set(result["layers"]) == layers
    assert result["move"] == {"uci": "g8f6", "san": "Nf6"}
    assert result["best"] == {"uci": "g7g6", "san": "g6"}
    assert result["presentation"]["ask_before_diagnosis"] is True
    if "plan" in layers:
        assert result["layers"]["plan"] == {"error": "not_implemented"}


def test_tactical_layer_lists_refutation_then_best(annotation) -> None:  # type: ignore[no-untyped-def]
    result = explain_move(
        chess.Board(BEFORE_NF6), mv("g8f6"), annotation=annotation, depth="short", mobility_delta=5
    )
    tactical = result["layers"]["tactical"]
    assert [f["type"] for f in tactical] == ["refutation_line", "best_line"]
    assert tactical[0]["motifs"] == ["mate", "mateIn1"]


def test_explain_without_analysis_still_gives_direct_facts() -> None:
    board = chess.Board("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1")
    result = explain_move(board, mv("b5c7"), annotation=None, depth="short", mobility_delta=5)
    assert result["best"] is None
    assert result["layers"]["tactical"] == []
    assert result["layers"]["direct"][0]["type"] == "check"


def test_illegal_move_rejected() -> None:
    with pytest.raises(ValueError):
        explain_move(chess.Board(), mv("e2e5"), annotation=None, depth="short", mobility_delta=5)
