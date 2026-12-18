"""Bộ trích đặc trưng thế cờ bằng python-chess (không dùng engine).

Cung cấp sự kiện cho tầng 1 (trực tiếp: quân bị tấn công, quân treo, trao đổi theo SEE) và tầng 3 (thế cờ:
cấu trúc tốt, an toàn vua, hoạt động quân, cặp tượng, cột mở, tiền đồn) của ``explain_move``.
Mỗi sự kiện là dict có ``type`` (mã ổn định để dịch theo mẫu) và tham số; không có câu chữ tự do.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import chess

PIECE_VALUE = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 100,
}
COLOR_NAME = {chess.WHITE: "white", chess.BLACK: "black"}

Fact = dict[str, Any]


def piece_ref(board: chess.Board, square: chess.Square) -> dict[str, str]:
    """Mô tả quân trên ô cho sự kiện: {"piece": "N", "square": "f3"} (chữ hoa: Trắng, thường: Đen)."""
    piece = board.piece_at(square)
    return {"piece": piece.symbol() if piece else "?", "square": chess.square_name(square)}


# --- trao đổi tĩnh (SEE) --------------------------------------------------------------------


def _least_valuable_attacker(
    board: chess.Board, square: chess.Square, color: chess.Color
) -> chess.Square | None:
    best: chess.Square | None = None
    for sq in board.attackers(color, square):
        piece = board.piece_at(sq)
        if piece is None or _pinned_away(board, color, sq, square):
            continue  # quân bị ghim không được rời đường ghim
        if (
            best is None
            or PIECE_VALUE[piece.piece_type] < PIECE_VALUE[board.piece_type_at(best) or chess.KING]
        ):
            best = sq
    return best


def see(board: chess.Board, move: chess.Move) -> int:
    """Static exchange evaluation của nước ăn ``move`` (đơn vị quân: tốt = 1) từ góc nhìn bên đi.

    Nước không ăn quân trả 0 nếu quân đi tới ô an toàn, hoặc âm nếu quân đi vào ô bị ăn mất lợi.
    """
    if move not in board.legal_moves:
        raise ValueError(f"nước không hợp lệ: {move}")
    target = move.to_square
    mover = board.piece_at(move.from_square)
    assert mover is not None
    captured = board.piece_at(target)
    gain = [PIECE_VALUE[captured.piece_type] if captured else 0]
    if board.is_en_passant(move):
        gain[0] = 1
    on_square = PIECE_VALUE[move.promotion or mover.piece_type]
    if move.promotion:
        gain[0] += PIECE_VALUE[move.promotion] - 1
    b = board.copy(stack=False)
    b.push(move)
    side = b.turn
    while True:
        attacker = _least_valuable_attacker(b, target, side)
        if attacker is None:
            break
        attacker_type = b.piece_type_at(attacker)
        assert attacker_type is not None
        gain.append(on_square - gain[-1])
        on_square = PIECE_VALUE[attacker_type]
        if attacker_type == chess.KING and b.attackers(not side, target):
            gain.pop()  # vua không được ăn vào ô còn bị kiểm soát
            break
        capture = chess.Move(attacker, target)
        if b.piece_type_at(attacker) == chess.PAWN and chess.square_rank(target) in (0, 7):
            capture = chess.Move(attacker, target, promotion=chess.QUEEN)
        b.push(capture)
        side = b.turn
    # Lùi ngược: mỗi bên chỉ tiếp tục ăn khi có lợi.
    for i in range(len(gain) - 1, 0, -1):
        gain[i - 1] = -max(-gain[i - 1], gain[i])
    return gain[0]


# --- tầng 1: tác động trực tiếp ------------------------------------------------------------


def is_hanging(board: chess.Board, square: chess.Square) -> bool:
    """Quân trên ``square`` bị đối phương ăn có lợi ngay (không được bảo vệ, hoặc bị quân rẻ hơn tấn công)."""
    piece = board.piece_at(square)
    if piece is None or piece.piece_type == chess.KING:
        return False
    enemy = not piece.color
    attackers = [sq for sq in board.attackers(enemy, square) if not _pinned_away(board, enemy, sq, square)]
    if not attackers:
        return False
    if not board.attackers(piece.color, square):
        return True
    cheapest = min(PIECE_VALUE[board.piece_type_at(sq) or chess.KING] for sq in attackers)
    return cheapest < PIECE_VALUE[piece.piece_type]


def _pinned_away(board: chess.Board, color: chess.Color, sq: chess.Square, target: chess.Square) -> bool:
    if not board.is_pinned(color, sq):
        return False
    return not bool(board.pin(color, sq) & chess.BB_SQUARES[target])


def hanging_pieces(board: chess.Board, color: chess.Color) -> set[chess.Square]:
    return {sq for sq in chess.SquareSet(board.occupied_co[color]) if is_hanging(board, sq)}


def direct_facts(board: chess.Board, move: chess.Move) -> list[Fact]:
    """Tầng 1: nước ``move`` (của bên đang đi trong ``board``) làm gì ngay."""
    me = board.turn
    after = board.copy(stack=False)
    after.push(move)
    facts: list[Fact] = []
    mover = board.piece_at(move.from_square)
    assert mover is not None
    moved = {
        "piece": mover.symbol(),
        "from": chess.square_name(move.from_square),
        "to": chess.square_name(move.to_square),
    }

    if after.is_checkmate():
        facts.append({"type": "checkmate", **moved})
    elif after.is_check():
        facts.append({"type": "check", **moved})

    exchange = see(board, move)
    # Quân đối phương ăn lại (quân rẻ nhất tấn công ô đến) khi trao đổi thiệt.
    taker = _least_valuable_attacker(after, move.to_square, not me) if exchange < 0 else None
    by = {"by": piece_ref(after, taker)} if taker is not None else {}
    if board.is_capture(move):
        captured = board.piece_at(move.to_square)
        facts.append(
            {
                "type": "capture",
                **moved,
                "captured": captured.symbol() if captured else ("p" if me == chess.WHITE else "P"),
                "see": exchange,
                **by,
            }
        )
    elif exchange < 0:
        facts.append({"type": "moves_into_attack", **moved, "see": exchange, **by})

    # Quân đối phương mới bị quân vừa đi tấn công (không tính vua: đã có check). Chỉ nêu mục tiêu đáng kể:
    # quân giá trị không thấp hơn, hoặc quân không được bảo vệ.
    before_targets = board.attacks(move.from_square) & board.occupied_co[not me]
    new_targets = after.attacks(move.to_square) & after.occupied_co[not me] & ~before_targets
    for sq in chess.SquareSet(new_targets):
        piece = after.piece_at(sq)
        if piece is None or piece.piece_type == chess.KING:
            continue
        if PIECE_VALUE[piece.piece_type] >= PIECE_VALUE[mover.piece_type] or not after.attackers(not me, sq):
            facts.append({"type": "attacks", **moved, "target": piece_ref(after, sq)})

    # Quân của mình bị bỏ treo sau nước đi (mới treo so với trước).
    hanging_before = hanging_pieces(board, me)
    for sq in sorted(hanging_pieces(after, me) - hanging_before - {move.to_square}):
        facts.append({"type": "leaves_hanging", **moved, "target": piece_ref(after, sq)})
    # Quân đang treo được cứu (không nêu khi chính quân bảo vệ bị ăn mất: bảo vệ chỉ là hình thức).
    for sq in sorted(hanging_before - hanging_pieces(after, me) - {move.from_square}):
        if exchange < 0:
            break
        facts.append({"type": "defends", **moved, "target": piece_ref(after, sq)})
    if move.from_square in hanging_before and not is_hanging(after, move.to_square):
        facts.append({"type": "saves_piece", **moved})
    return facts


# --- tầng 3: đặc trưng thế cờ -------------------------------------------------------------


@dataclass(frozen=True)
class SideFeatures:
    isolated_pawns: tuple[str, ...]
    doubled_pawns: tuple[str, ...]
    passed_pawns: tuple[str, ...]
    pawn_islands: int
    king_shield: int  # số tốt mình ở 3 cột quanh vua, 1-2 hàng phía trước
    king_open_files: tuple[str, ...]  # cột mở/nửa mở (không có tốt mình) cạnh vua
    castled: bool
    mobility: int
    bishop_pair: bool
    rooks_on_open_files: tuple[str, ...]
    outposts: tuple[
        str, ...
    ]  # mã/tượng ở nửa sân đối phương, được tốt bảo vệ, tốt đối phương không đuổi được
    hanging: tuple[str, ...]


@dataclass(frozen=True)
class PositionFeatures:
    white: SideFeatures
    black: SideFeatures
    open_files: tuple[str, ...]

    def side(self, color: chess.Color) -> SideFeatures:
        return self.white if color == chess.WHITE else self.black

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def _files_with_pawns(board: chess.Board, color: chess.Color) -> dict[int, list[chess.Square]]:
    files: dict[int, list[chess.Square]] = {}
    for sq in board.pieces(chess.PAWN, color):
        files.setdefault(chess.square_file(sq), []).append(sq)
    return files


def _is_passed(board: chess.Board, sq: chess.Square, color: chess.Color) -> bool:
    file, rank = chess.square_file(sq), chess.square_rank(sq)
    for enemy in board.pieces(chess.PAWN, not color):
        ef, er = chess.square_file(enemy), chess.square_rank(enemy)
        if abs(ef - file) <= 1 and (er > rank if color == chess.WHITE else er < rank):
            return False
    return True


def _pawn_can_attack(board: chess.Board, sq: chess.Square, by: chess.Color) -> bool:
    """Tốt của ``by`` có thể (bây giờ hoặc sau khi tiến) tấn công ô ``sq``."""
    file, rank = chess.square_file(sq), chess.square_rank(sq)
    for p in board.pieces(chess.PAWN, by):
        pf, pr = chess.square_file(p), chess.square_rank(p)
        if abs(pf - file) == 1 and (pr < rank if by == chess.WHITE else pr > rank):
            return True
    return False


def _side_features(board: chess.Board, color: chess.Color) -> SideFeatures:
    pawns = _files_with_pawns(board, color)
    enemy_pawns = _files_with_pawns(board, not color)
    isolated = sorted(
        chess.square_name(sq)
        for f, sqs in pawns.items()
        if f - 1 not in pawns and f + 1 not in pawns
        for sq in sqs
    )
    doubled = sorted(chess.square_name(sq) for sqs in pawns.values() if len(sqs) > 1 for sq in sqs)
    passed = sorted(
        chess.square_name(sq) for sq in board.pieces(chess.PAWN, color) if _is_passed(board, sq, color)
    )
    islands, prev = 0, -2
    for f in sorted(pawns):
        if f != prev + 1:
            islands += 1
        prev = f

    king = board.king(color)
    shield, king_files = 0, []
    castled = False
    if king is not None:
        kf, kr = chess.square_file(king), chess.square_rank(king)
        step = 1 if color == chess.WHITE else -1
        castled = kf in (6, 7, 1, 2) and kr == (0 if color == chess.WHITE else 7)
        for f in range(max(0, kf - 1), min(7, kf + 1) + 1):
            for d in (1, 2):
                r = kr + step * d
                if 0 <= r <= 7 and board.piece_at(chess.square(f, r)) == chess.Piece(chess.PAWN, color):
                    shield += 1
            if f not in pawns:
                king_files.append(chess.FILE_NAMES[f])

    turn_board = board.copy(stack=False)
    turn_board.turn = color
    turn_board.ep_square = None
    mobility = sum(
        1 for m in turn_board.pseudo_legal_moves if turn_board.piece_type_at(m.from_square) != chess.PAWN
    )

    open_files = {f for f in range(8) if f not in pawns and f not in enemy_pawns}
    rooks_open = sorted(
        chess.square_name(sq) for sq in board.pieces(chess.ROOK, color) if chess.square_file(sq) in open_files
    )
    outposts = []
    for pt in (chess.KNIGHT, chess.BISHOP):
        for sq in board.pieces(pt, color):
            rank = chess.square_rank(sq)
            enemy_half = rank >= 4 if color == chess.WHITE else rank <= 3
            pawn_guarded = any(board.piece_type_at(a) == chess.PAWN for a in board.attackers(color, sq))
            if enemy_half and pawn_guarded and not _pawn_can_attack(board, sq, not color):
                outposts.append(chess.square_name(sq))
    return SideFeatures(
        isolated_pawns=tuple(isolated),
        doubled_pawns=tuple(doubled),
        passed_pawns=tuple(passed),
        pawn_islands=islands,
        king_shield=shield,
        king_open_files=tuple(king_files),
        castled=castled,
        mobility=mobility,
        bishop_pair=len(board.pieces(chess.BISHOP, color)) >= 2,
        rooks_on_open_files=tuple(rooks_open),
        outposts=tuple(sorted(outposts)),
        hanging=tuple(sorted(chess.square_name(sq) for sq in hanging_pieces(board, color))),
    )


def position_features(board: chess.Board) -> PositionFeatures:
    pawns_w = _files_with_pawns(board, chess.WHITE)
    pawns_b = _files_with_pawns(board, chess.BLACK)
    open_files = tuple(chess.FILE_NAMES[f] for f in range(8) if f not in pawns_w and f not in pawns_b)
    return PositionFeatures(
        white=_side_features(board, chess.WHITE),
        black=_side_features(board, chess.BLACK),
        open_files=open_files,
    )


_LIST_FEATURES = ("isolated_pawns", "doubled_pawns", "passed_pawns", "king_open_files", "outposts")
_PAWN_FEATURES = frozenset({"isolated_pawns", "doubled_pawns", "passed_pawns"})


def _only_king_and_pawns(board: chess.Board, color: chess.Color) -> bool:
    return not any(board.pieces(pt, color) for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN))


def unstoppable_pawns(board: chess.Board, color: chess.Color) -> dict[str, int]:
    """Tốt thông của ``color`` mà vua đối phương không đuổi kịp (đối phương chỉ còn vua và tốt): ô -> số
    nước tới phong cấp. Mô phỏng đua nước: vua bắt kịp nếu ăn được tốt trên đường đi hoặc đứng chặn trước
    khi tốt tới. Giả định thận trọng: vua tới được ô tốt là ăn được (dù tốt có được bảo vệ). Bỏ qua tốt còn
    ở hàng xuất phát và tốt có quân chắn đường."""
    if not _only_king_and_pawns(board, not color):
        return {}
    king = board.king(not color)
    if king is None:
        return {}
    step = 8 if color == chess.WHITE else -8
    last_rank = 7 if color == chess.WHITE else 0
    start_rank = 1 if color == chess.WHITE else 6
    out: dict[str, int] = {}
    for sq in board.pieces(chess.PAWN, color):
        rank = chess.square_rank(sq)
        if rank == start_rank or not _is_passed(board, sq, color):
            continue
        path = [sq]
        while chess.square_rank(path[-1]) != last_rank:
            path.append(path[-1] + step)
        if any(board.piece_at(x) for x in path[1:]):
            continue
        # Bên có tốt đi trước thì tốt tiến một ô rồi mới tới lượt vua.
        if board.turn == color:
            path = path[1:]
        n = len(path) - 1
        caught = any(chess.square_distance(king, path[j]) <= j + 1 for j in range(n)) or (
            chess.square_distance(king, path[n]) <= n
        )
        if not caught:
            out[chess.square_name(sq)] = n + (1 if board.turn == color else 0)
    return out


def positional_facts(board: chess.Board, move: chess.Move, *, mobility_delta: int) -> list[Fact]:
    """Tầng 3: những gì nước đi thay đổi lâu dài, cho cả hai bên (``side``: "own"/"opponent")."""
    me = board.turn
    after = board.copy(stack=False)
    after.push(move)
    before_f, after_f = position_features(board), position_features(after)
    facts: list[Fact] = []
    pawn_move = board.piece_type_at(move.from_square) == chess.PAWN
    src, dst = chess.square_name(move.from_square), chess.square_name(move.to_square)
    captured: str | None = None
    if board.is_capture(move):
        cap_sq = move.to_square
        if board.is_en_passant(move):
            cap_sq += -8 if me == chess.WHITE else 8
        captured = chess.square_name(cap_sq)
    for color, who in ((me, "own"), (not me, "opponent")):
        b, a = before_f.side(color), after_f.side(color)
        for name in _LIST_FEATURES:
            before_set = set(getattr(b, name))
            if name in _PAWN_FEATURES and color == me and pawn_move and src in before_set:
                # Cùng một quân tốt đổi ô: không phải "mất" ở ô cũ và "thêm" ở ô mới.
                before_set.discard(src)
                if not move.promotion:
                    before_set.add(dst)
            if name in _PAWN_FEATURES and color != me and captured is not None:
                before_set.discard(captured)  # tốt bị ăn: đã nêu ở sự kiện ăn quân
            gained = sorted(set(getattr(a, name)) - before_set)
            lost = sorted(before_set - set(getattr(a, name)))
            if gained:
                facts.append({"type": f"{name}_gained", "side": who, "squares": gained})
            if lost:
                facts.append({"type": f"{name}_lost", "side": who, "squares": lost})
        if a.king_shield < b.king_shield:
            facts.append(
                {"type": "king_shield_weakened", "side": who, "before": b.king_shield, "after": a.king_shield}
            )
        if a.castled and not b.castled:
            facts.append({"type": "castled", "side": who})
        if b.bishop_pair and not a.bishop_pair:
            facts.append({"type": "bishop_pair_lost", "side": who})
        if a.pawn_islands > b.pawn_islands:
            facts.append(
                {
                    "type": "pawn_islands_increased",
                    "side": who,
                    "before": b.pawn_islands,
                    "after": a.pawn_islands,
                }
            )
        if a.mobility - b.mobility >= mobility_delta:
            facts.append({"type": "mobility_up", "side": who, "before": b.mobility, "after": a.mobility})
        elif b.mobility - a.mobility >= mobility_delta:
            facts.append({"type": "mobility_down", "side": who, "before": b.mobility, "after": a.mobility})
        if (
            color == me
            and pawn_move
            and not move.promotion
            and src in b.passed_pawns
            and dst in a.passed_pawns
            and dst not in unstoppable_pawns(after, color)  # đã nêu bằng unstoppable_pawn
        ):
            last = 7 if me == chess.WHITE else 0
            facts.append(
                {
                    "type": "passed_pawn_advanced",
                    "side": who,
                    "from": src,
                    "to": dst,
                    "to_promotion": abs(last - chess.square_rank(move.to_square)),
                }
            )
        # Tốt thông vua đối phương không đuổi kịp: nêu khi mới có, khi chính nó vừa tiến, và khi mất.
        before_run = unstoppable_pawns(board, color)
        after_run = unstoppable_pawns(after, color)
        for sq, moves in sorted(after_run.items()):
            pushed = color == me and pawn_move and sq == dst
            if pushed or sq not in before_run:
                facts.append({"type": "unstoppable_pawn", "side": who, "square": sq, "promotes_in": moves})
        for sq in sorted(before_run):
            moved_on = color == me and pawn_move and sq == src and dst in after_run
            if sq not in after_run and not moved_on and sq != captured:
                facts.append({"type": "unstoppable_pawn_lost", "side": who, "square": sq})
    opened = sorted(set(after_f.open_files) - set(before_f.open_files))
    if opened:
        facts.append({"type": "file_opened", "files": opened})
    return facts
