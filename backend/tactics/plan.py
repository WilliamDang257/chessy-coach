"""Tầng 4 (kế hoạch) và tầng 5 (nguyên tắc) của ``explain_move``, suy ra theo quy tắc.

Kế hoạch: các nước quân của bên được giải thích trong biến tốt nhất của Stockfish (quân nào đi đâu), cộng
ý tưởng rút từ đặc trưng thế cờ (cột mở cho xe, tốt thông, tốt yếu của đối phương, vua đối phương lộ...).
Nguyên tắc: mã nguyên tắc rút từ sự kiện của các tầng trước và nhãn tư duy, kèm chủ đề puzzle để luyện.
Không có câu chữ tự do: Claude/UI diễn đạt theo mã (coach-rules mục 4).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

import chess

from backend.tactics.features import PositionFeatures, position_features

MAX_PIECE_MOVES = 3
MAX_IDEAS = 3
MAX_PRINCIPLES = 2


def plan_facts(
    board_after: chess.Board, me: chess.Color, pv: Sequence[chess.Move] | None, *, endgame: bool
) -> list[dict[str, Any]]:
    """Kế hoạch cho bên ``me`` từ thế cờ ``board_after``; ``pv`` là biến tốt nhất bắt đầu từ thế đó."""
    facts: list[dict[str, Any]] = []
    if pv:
        b = board_after.copy(stack=False)
        for move in pv:
            if move not in b.legal_moves:
                break
            if b.turn == me and len(facts) < MAX_PIECE_MOVES:
                piece = b.piece_at(move.from_square)
                assert piece is not None
                fact: dict[str, Any] = {
                    "piece": piece.symbol().upper() + chess.square_name(move.from_square),
                    "target": chess.square_name(move.to_square),
                }
                if b.is_capture(move):
                    fact["capture"] = True
                facts.append(fact)
            b.push(move)
    facts.extend(_ideas(board_after, me, position_features(board_after), endgame=endgame))
    return facts


def _ideas(
    board: chess.Board, me: chess.Color, f: PositionFeatures, *, endgame: bool
) -> list[dict[str, Any]]:
    mine, theirs = f.side(me), f.side(not me)
    ideas: list[dict[str, Any]] = []
    if not mine.castled and not endgame and board.has_castling_rights(me):
        ideas.append({"idea": "castle"})
    if f.open_files and board.pieces(chess.ROOK, me) and not mine.rooks_on_open_files:
        ideas.append({"idea": "rook_to_open_file", "files": list(f.open_files)})
    if mine.passed_pawns:
        ideas.append({"idea": "push_passed_pawn", "squares": list(mine.passed_pawns)})
    if theirs.isolated_pawns:
        ideas.append({"idea": "target_weak_pawns", "squares": list(theirs.isolated_pawns)})
    if not endgame and theirs.king_shield <= 1 and theirs.king_open_files:
        ideas.append({"idea": "attack_king", "files": list(theirs.king_open_files)})
    if not endgame and mine.king_shield <= 1 and mine.king_open_files:
        ideas.append({"idea": "improve_king_safety"})
    if mine.outposts:
        ideas.append({"idea": "keep_outpost", "squares": list(mine.outposts)})
    return ideas[:MAX_IDEAS]


# mã nguyên tắc -> chủ đề puzzle Lichess để luyện
PRINCIPLE_THEMES: dict[str, tuple[str, ...]] = {
    "check_hanging_pieces": ("hangingPiece",),
    "watch_double_attacks": ("fork", "doubleCheck"),
    "avoid_line_ups": ("pin", "skewer"),
    "watch_discoveries": ("discoveredAttack",),
    "king_safety_first": ("kingsideAttack", "mateIn2"),
    "back_rank_awareness": ("backRankMate",),
    "look_for_forcing_moves": (),
    "ask_what_opponent_wants": ("defensiveMove",),
    "blunder_check": ("hangingPiece",),
    "manage_clock": (),
    "question_free_material": ("trappedPiece",),
    "convert_simply": ("advantage", "endgame"),
    "keep_king_shelter": ("kingsideAttack",),
    "avoid_pawn_weaknesses": (),
    "develop_and_castle": (),
    "make_a_plan": (),
    "calculate_defence": ("defensiveMove",),
}

_MOTIF_PRINCIPLE = {
    "fork": "watch_double_attacks",
    "doubleCheck": "watch_double_attacks",
    "pin": "avoid_line_ups",
    "skewer": "avoid_line_ups",
    "discoveredAttack": "watch_discoveries",
    "hangingPiece": "check_hanging_pieces",
    "capturingDefender": "check_hanging_pieces",
    "backRankMate": "back_rank_awareness",
    "mate": "king_safety_first",
    "smotheredMate": "king_safety_first",
}
_MINDSET_PRINCIPLE = {
    "no_threat_check": "ask_what_opponent_wants",
    "no_blunder_check": "blunder_check",
    "no_cct": "look_for_forcing_moves",
    "rushed": "blunder_check",
    "greedy": "question_free_material",
    "no_plan": "make_a_plan",
    "let_go": "convert_simply",
    "time_panic": "manage_clock",
    "miscalculation": "calculate_defence",
}


def principle_facts(
    *,
    variant: str,
    motifs: Iterable[str],
    direct: Iterable[dict[str, Any]],
    positional: Iterable[dict[str, Any]],
    mindset: str | None,
) -> list[dict[str, Any]]:
    """Mã nguyên tắc rút ra (tối đa MAX_PRINCIPLES), ưu tiên: đòn chiến thuật, sự kiện trực tiếp, tư duy,
    thế cờ. Nước tốt chỉ rút nguyên tắc tích cực (nhập thành, giữ cấu trúc)."""
    motifs = list(motifs)
    ids: list[str] = []
    direct_types = {f.get("type") for f in direct}
    own_positional = {f.get("type") for f in positional if f.get("side") == "own"}
    if variant == "good":
        if "castled" in own_positional:
            ids.append("develop_and_castle")
        if motifs:
            ids.append("look_for_forcing_moves")
    else:
        if variant == "missed_tactic":
            ids.append("look_for_forcing_moves")
        ids.extend(_MOTIF_PRINCIPLE[m] for m in motifs if m in _MOTIF_PRINCIPLE)
        if direct_types & {"leaves_hanging", "moves_into_attack"}:
            ids.append("check_hanging_pieces")
        if mindset in _MINDSET_PRINCIPLE:
            ids.append(_MINDSET_PRINCIPLE[mindset])
        if "king_shield_weakened" in own_positional:
            ids.append("keep_king_shelter")
        if own_positional & {"isolated_pawns_gained", "doubled_pawns_gained", "pawn_islands_increased"}:
            ids.append("avoid_pawn_weaknesses")
    unique = list(dict.fromkeys(ids))[:MAX_PRINCIPLES]
    out: list[dict[str, Any]] = []
    for pid in unique:
        item: dict[str, Any] = {"id": pid}
        if PRINCIPLE_THEMES[pid]:
            item["puzzle_themes"] = list(PRINCIPLE_THEMES[pid])
        out.append(item)
    return out
