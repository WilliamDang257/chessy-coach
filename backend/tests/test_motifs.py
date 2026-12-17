"""Nhận diện motif trên các thế cờ kinh điển dựng tay (mỗi motif có biến xác nhận)."""

import chess
import pytest

from backend.tactics.motifs import detect_motifs


def line(fen: str, *ucis: str) -> list[str]:
    board = chess.Board(fen)
    return detect_motifs(board, [chess.Move.from_uci(u) for u in ucis])


@pytest.mark.parametrize(
    ("fen", "pv", "expected"),
    [
        # Mã chiếu đôi vua và xe rồi ăn xe
        ("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1", ["b5c7", "e8d8", "c7a8"], {"fork"}),
        # Tượng ghim mã vào vua
        ("4k3/8/2n5/8/8/8/8/4KB2 w - - 0 1", ["f1b5"], {"pin"}),
        # Xe chiếu vua, vua chạy, xe ăn hậu phía sau
        ("8/8/8/2k3q1/8/8/8/R6K w - - 0 1", ["a1a5", "c5d4", "a5g5"], {"skewer"}),
        # Tượng đi mở cột cho xe: chiếu đôi
        ("4k3/8/8/8/4B3/8/8/4R1K1 w - - 0 1", ["e4c6"], {"doubleCheck", "discoveredAttack"}),
        # Chiếu hết hàng cuối
        ("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", ["a1a8"], {"mate", "mateIn1", "backRankMate"}),
        # Chiếu hết ngạt
        ("6rk/6pp/8/6N1/8/8/8/6K1 w - - 0 1", ["g5f7"], {"mate", "mateIn1", "smotheredMate"}),
        # Ăn quân không được bảo vệ
        ("4k3/8/8/3n4/8/8/8/3QK3 w - - 0 1", ["d1d5"], {"hangingPiece"}),
        # Phong cấp
        ("4k3/P7/8/8/8/8/8/4K3 w - - 0 1", ["a7a8q"], {"promotion"}),
        # Diệt quân bảo vệ duy nhất của tượng e4 rồi ăn tượng
        ("4k3/6p1/5n2/6B1/4b3/3Q4/8/4K3 w - - 0 1", ["g5f6", "g7f6", "d3e4"], {"capturingDefender"}),
    ],
)
def test_classic_motifs(fen: str, pv: list[str], expected: set[str]) -> None:
    assert expected <= set(line(fen, *pv))


def test_quiet_line_has_no_motif() -> None:
    assert line(chess.STARTING_FEN, "e2e4", "e7e5", "g1f3", "b8c6") == []


def test_mate_in_two_counts_attacker_moves() -> None:
    # Hai xe: biến chưa kết thúc bằng chiếu hết thì không có motif mate
    motifs = line("6k1/8/8/8/8/8/R7/1R4K1 w - - 0 1", "b1b8", "g8g7", "a2a7")
    assert "mate" not in motifs  # chưa hết: biến không kết thúc bằng chiếu hết
    motifs = line("7k/8/8/8/8/8/R7/1R4K1 w - - 0 1", "a2a7", "h8g8", "b1b8")
    assert {"mate", "mateIn2", "backRankMate"} <= set(motifs)


def test_order_is_stable_and_unique() -> None:
    motifs = line("4k3/8/8/8/4B3/8/8/4R1K1 w - - 0 1", "e4c6")
    assert motifs == sorted(set(motifs), key=motifs.index)
    assert motifs.index("doubleCheck") < motifs.index("discoveredAttack")
