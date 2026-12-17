"""Nhận diện motif chiến thuật trong một biến (PV) của Stockfish.

Tên motif theo chủ đề puzzle của Lichess (``fork``, ``pin``, ``skewer``, ``discoveredAttack``,
``doubleCheck``,
``hangingPiece``, ``capturingDefender``, ``promotion``, ``mateIn1``…, ``backRankMate``, ``smotheredMate``) để
nối thẳng với bộ lọc puzzle ở giai đoạn sau. Motif chỉ được nêu khi biến xác nhận nó (ví dụ fork thì bên tấn
công ăn được một trong các quân bị tấn công), nên đây là sự kiện từ engine chứ không phải phỏng đoán.
"""

from __future__ import annotations

from collections.abc import Sequence

import chess

from backend.tactics.features import PIECE_VALUE, is_hanging

MOTIF_ORDER = (
    "mate",
    "backRankMate",
    "smotheredMate",
    "doubleCheck",
    "fork",
    "skewer",
    "pin",
    "discoveredAttack",
    "capturingDefender",
    "hangingPiece",
    "promotion",
)


def _value(board: chess.Board, sq: chess.Square) -> int:
    pt = board.piece_type_at(sq)
    return PIECE_VALUE[pt] if pt else 0


def _later_captures(
    boards: Sequence[chess.Board], moves: Sequence[chess.Move], start: int, attacker: chess.Color
) -> set[chess.Square]:
    """Các ô mà ``attacker`` ăn quân trong phần còn lại của biến (từ nước ``start``)."""
    out: set[chess.Square] = set()
    for i in range(start, len(moves)):
        if boards[i].turn == attacker and boards[i].is_capture(moves[i]):
            out.add(moves[i].to_square)
    return out


def _fork_targets(after: chess.Board, sq: chess.Square, attacker: chess.Color) -> set[chess.Square]:
    """Quân đối phương bị quân trên ``sq`` tấn công mà đáng kể: vua, quân giá trị hơn, hoặc quân treo."""
    mover_value = _value(after, sq)
    targets: set[chess.Square] = set()
    for t in chess.SquareSet(after.attacks(sq) & after.occupied_co[not attacker]):
        if (
            after.piece_type_at(t) == chess.KING
            or _value(after, t) > mover_value
            or not after.attackers(not attacker, t)
        ):
            targets.add(t)
    return targets


def _beyond(board: chess.Board, slider: chess.Square, first: chess.Square) -> chess.Square | None:
    """Quân đầu tiên phía sau ``first`` trên đường thẳng từ ``slider`` qua ``first``."""
    ray = chess.ray(slider, first)
    if not ray:
        return None
    df = chess.square_file(first) - chess.square_file(slider)
    dr = chess.square_rank(first) - chess.square_rank(slider)
    step_f = (df > 0) - (df < 0)
    step_r = (dr > 0) - (dr < 0)
    f, r = chess.square_file(first) + step_f, chess.square_rank(first) + step_r
    while 0 <= f <= 7 and 0 <= r <= 7:
        sq = chess.square(f, r)
        if board.piece_at(sq) is not None:
            return sq
        f, r = f + step_f, r + step_r
    return None


def _mate_motifs(final: chess.Board) -> list[str]:
    out: list[str] = []
    king = final.king(final.turn)
    if king is None:
        return out
    checkers = list(final.checkers())
    back_rank = 0 if final.turn == chess.WHITE else 7
    if (
        chess.square_rank(king) == back_rank
        and len(checkers) == 1
        and final.piece_type_at(checkers[0]) in (chess.ROOK, chess.QUEEN)
        and chess.square_rank(checkers[0]) == back_rank
    ):
        out.append("backRankMate")
    if len(checkers) == 1 and final.piece_type_at(checkers[0]) == chess.KNIGHT:
        neighbours = chess.SquareSet(chess.BB_KING_ATTACKS[king])
        if all(final.color_at(sq) == final.turn for sq in neighbours):
            out.append("smotheredMate")
    return out


def detect_motifs(board: chess.Board, pv: Sequence[chess.Move], *, max_plies: int = 8) -> list[str]:
    """Motif của bên đang đi trong ``board`` khi chơi theo ``pv``. Trả danh sách theo ``MOTIF_ORDER``."""
    attacker = board.turn
    moves: list[chess.Move] = []
    boards: list[chess.Board] = []
    b = board.copy(stack=False)
    for move in pv[:max_plies]:
        if move not in b.legal_moves:
            break
        boards.append(b.copy(stack=False))
        moves.append(move)
        b.push(move)
    found: set[str] = set()
    if not moves:
        return []

    if b.is_checkmate() and b.turn != attacker:
        n = sum(1 for x in boards if x.turn == attacker)
        found.update({"mate", f"mateIn{n}"})
        found.update(_mate_motifs(b))

    for i, move in enumerate(moves):
        before = boards[i]
        if before.turn != attacker:
            continue
        after = boards[i + 1] if i + 1 < len(boards) else b
        later = _later_captures([*boards, b], moves, i + 1, attacker)
        mated_later = "mate" in found

        if len(after.checkers()) >= 2:
            found.add("doubleCheck")
        if move.promotion:
            found.add("promotion")
        if i == 0 and before.is_capture(move) and is_hanging(before, move.to_square):
            found.add("hangingPiece")

        # Fork: quân vừa đi tấn công hai mục tiêu đáng kể, và biến ăn được một trong số đó (hoặc chiếu hết).
        targets = _fork_targets(after, move.to_square, attacker)
        if len(targets) >= 2 and (targets & later or mated_later):
            found.add("fork")

        # Ghim/xiên do quân trượt vừa đi tạo ra.
        if after.piece_type_at(move.to_square) in (chess.BISHOP, chess.ROOK, chess.QUEEN):
            for t in chess.SquareSet(after.attacks(move.to_square) & after.occupied_co[not attacker]):
                behind = _beyond(after, move.to_square, t)
                if behind is None or after.color_at(behind) == attacker:
                    continue
                front_v, back_v = _value(after, t), _value(after, behind)
                if front_v > back_v and behind in later:
                    found.add("skewer")
                elif (
                    back_v > front_v
                    and back_v >= PIECE_VALUE[chess.ROOK]
                    and (t in later or after.is_pinned(not attacker, t))
                ):
                    found.add("pin")

        # Đòn mở: quân khác (không phải quân vừa đi) mới tấn công vua hoặc quân đáng kể.
        for slider in chess.SquareSet(
            after.occupied_co[attacker] & (after.bishops | after.rooks | after.queens)
        ):
            if slider == move.to_square:
                continue
            new = after.attacks(slider) & ~before.attacks(slider) & after.occupied_co[not attacker]
            for t in chess.SquareSet(new):
                if after.piece_type_at(t) == chess.KING or (
                    _value(after, t) >= PIECE_VALUE[chess.ROOK] and t in later
                ):
                    found.add("discoveredAttack")

        # Diệt quân bảo vệ: ăn quân đang giữ một quân khác, rồi ăn quân đó.
        if before.is_capture(move):
            defender = move.to_square
            for t in chess.SquareSet(before.occupied_co[not attacker]):
                if t == defender or t not in later:
                    continue
                guards = before.attackers(not attacker, t)
                if guards == chess.SquareSet(chess.BB_SQUARES[defender]) and before.attackers(attacker, t):
                    found.add("capturingDefender")
    return [m for m in MOTIF_ORDER if m in found] + sorted(m for m in found if m.startswith("mateIn"))
