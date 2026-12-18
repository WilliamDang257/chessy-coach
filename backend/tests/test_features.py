"""Bộ trích đặc trưng thế cờ: SEE, quân treo, sự kiện tầng 1 và tầng 3 trên thế cờ dựng tay."""

import chess
import pytest

from backend.tactics.features import (
    direct_facts,
    hanging_pieces,
    is_hanging,
    position_features,
    positional_facts,
    see,
    unstoppable_pawns,
)


def mv(board: chess.Board, uci: str) -> chess.Move:
    return chess.Move.from_uci(uci)


@pytest.mark.parametrize(
    ("fen", "uci", "expected"),
    [
        ("4k3/8/3p4/4n3/3P4/8/8/4K3 w - - 0 1", "d4e5", 2),  # PxN, pxP: +3 -1
        ("4k3/8/3p4/4p3/8/8/8/4QK2 w - - 0 1", "e1e5", -8),  # QxP, pxQ
        ("4k3/8/8/4p3/8/8/8/4RK2 w - - 0 1", "e1e5", 1),  # ăn tốt không được bảo vệ
        ("4k3/8/3p4/8/8/8/8/2N1K3 w - - 0 1", "c1b3", 0),  # nước thường, ô an toàn
        ("4k3/8/3p4/8/8/8/3N4/4K3 w - - 0 1", "d2c4", 0),  # c4 không bị tốt d6 tấn công
        ("4k3/8/3p4/8/8/1N6/8/4K3 w - - 0 1", "b3c5", -3),  # mã vào ô tốt d6 ăn được
        ("4k3/8/3p4/4p3/8/8/4R3/4RK2 w - - 0 1", "e2e5", -3),  # RxP pxR RxP: +1 -5 +1
    ],
)
def test_see(fen: str, uci: str, expected: int) -> None:
    board = chess.Board(fen)
    assert see(board, mv(board, uci)) == expected


def test_hanging_pieces() -> None:
    board = chess.Board("4k3/8/1b6/8/3N4/8/8/3QK3 w - - 0 1")  # mã d4 bị tượng b6 tấn công, hậu d1 giữ
    assert not is_hanging(board, chess.D4)
    board = chess.Board("4k3/8/1b6/8/3N4/8/8/4K2Q w - - 0 1")
    assert is_hanging(board, chess.D4)
    board = chess.Board(
        "4k3/8/8/2n5/8/1R6/1P6/4K3 w - - 0 1"
    )  # xe b3 được tốt giữ nhưng bị mã (rẻ hơn) tấn công
    assert hanging_pieces(board, chess.WHITE) == {chess.B3}


def test_direct_fork_with_check() -> None:
    board = chess.Board("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1")
    facts = direct_facts(board, mv(board, "b5c7"))
    types = [f["type"] for f in facts]
    assert types[0] == "check"
    assert {
        "type": "attacks",
        "piece": "N",
        "from": "b5",
        "to": "c7",
        "target": {"piece": "r", "square": "a8"},
    } in facts


def test_direct_leaves_piece_hanging_and_defends() -> None:
    board = chess.Board("4k3/8/1b6/8/3N4/8/8/3QK3 w - - 0 1")
    facts = direct_facts(board, mv(board, "d1h5"))
    assert {
        "type": "leaves_hanging",
        "piece": "Q",
        "from": "d1",
        "to": "h5",
        "target": {"piece": "N", "square": "d4"},
    } in facts

    board = chess.Board("4k3/8/1b6/8/3N4/8/8/4K2Q w - - 0 1")
    facts = direct_facts(board, mv(board, "h1h4"))  # hậu sang h4 giữ mã d4 theo hàng ngang
    assert any(f["type"] == "defends" and f["target"]["square"] == "d4" for f in facts)


def test_direct_bad_capture_and_checkmate() -> None:
    board = chess.Board("4k3/8/3p4/4p3/8/8/8/4QK2 w - - 0 1")
    facts = direct_facts(board, mv(board, "e1e5"))
    assert {"type": "capture", "piece": "Q", "from": "e1", "to": "e5", "captured": "p", "see": -8,
            "by": {"piece": "p", "square": "d6"}} in facts  # fmt: skip

    board = chess.Board("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1")
    facts = direct_facts(board, mv(board, "a1a8"))
    assert facts[0]["type"] == "checkmate"


def test_pawn_structure_features() -> None:
    board = chess.Board("4k3/p1pp4/8/8/8/2P5/P1P1P3/4K3 w - - 0 1")
    f = position_features(board)
    assert f.white.isolated_pawns == ("a2", "c2", "c3", "e2")
    assert f.white.doubled_pawns == ("c2", "c3")
    assert f.white.pawn_islands == 3
    assert f.black.isolated_pawns == ("a7",)
    assert f.black.pawn_islands == 2
    assert f.white.passed_pawns == () and f.black.passed_pawns == ()


def test_king_shield_weakened_by_pawn_push() -> None:
    board = chess.Board("6k1/8/8/8/8/8/5PPP/6K1 w - - 0 1")
    assert position_features(board).white.king_shield == 3
    facts = positional_facts(board, mv(board, "g2g4"), mobility_delta=5)
    assert {"type": "king_shield_weakened", "side": "own", "before": 3, "after": 2} in facts


def test_outpost_requires_no_enemy_pawn_challenge() -> None:
    safe = chess.Board("4k3/p6p/8/3N4/4P3/8/8/4K3 w - - 0 1")
    assert position_features(safe).white.outposts == ("d5",)
    challenged = chess.Board("4k3/p1p4p/8/3N4/4P3/8/8/4K3 w - - 0 1")
    assert position_features(challenged).white.outposts == ()


def test_capture_creates_doubled_pawns_for_recapturing_side() -> None:
    board = chess.Board("4k3/1pp5/2n5/8/8/8/8/2B1K2B w - - 0 1")
    board.push_uci("h1c6")  # Bxc6
    facts = positional_facts(board, mv(board, "b7c6"), mobility_delta=5)  # bxc6
    assert {"type": "doubled_pawns_gained", "side": "own", "squares": ["c6", "c7"]} in facts
    assert {"type": "bishop_pair_lost", "side": "opponent"} in facts  # bxc6 ăn tượng c6 của Trắng


def test_runaway_pawn_and_no_structure_noise() -> None:
    """Tàn cuộc từ ván thật: 57...Qxd4+?? để vua Trắng ăn hậu rồi bắt được tốt e4; 57...e3 tốt chạy thẳng."""
    board = chess.Board("4k3/7p/8/4K3/3Pp3/2q5/8/8 b - - 1 57")
    blunder = positional_facts(board, mv(board, "c3d4"), mobility_delta=5)
    assert {"type": "unstoppable_pawn_lost", "side": "own", "square": "e4"} in blunder
    # Tốt d4 bị ăn: không nêu lại "đối thủ mất tốt thông/tốt cô lập d4".
    assert not any(f["type"].startswith(("passed_pawns", "isolated_pawns")) for f in blunder)
    direct = direct_facts(board, mv(board, "c3d4"))
    assert next(f for f in direct if f["type"] == "capture")["by"] == {"piece": "K", "square": "e5"}
    assert not any(f["type"] == "defends" for f in direct)  # hậu bảo vệ e4 nhưng bị ăn mất

    best = positional_facts(board, mv(board, "e4e3"), mobility_delta=5)
    assert best == [{"type": "unstoppable_pawn", "side": "own", "square": "e3", "promotes_in": 2}]


def test_unstoppable_pawns_rule_of_square() -> None:
    # Trắng đi: tốt a5 cần 3 nước, vua đen h4 cách a8 7 ô -> không đuổi kịp.
    assert unstoppable_pawns(chess.Board("8/8/8/P7/7k/8/8/K7 w - - 0 1"), chess.WHITE) == {"a5": 3}
    # Đen đi trước và vua ở trong hình vuông -> đuổi kịp.
    assert unstoppable_pawns(chess.Board("8/8/8/P7/3k4/8/8/K7 b - - 0 1"), chess.WHITE) == {}
    # Đối phương còn quân ngoài vua và tốt: không kết luận.
    assert unstoppable_pawns(chess.Board("8/8/8/P7/7k/8/8/K5r1 w - - 0 1"), chess.WHITE) == {}
