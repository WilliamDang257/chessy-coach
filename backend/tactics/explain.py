"""``explain_move``: giải thích một nước theo tầng, mỗi tầng là danh sách sự kiện có cấu trúc.

Giai đoạn 2 có tầng 1 (trực tiếp), 2 (chiến thuật: biến phạt và biến tốt nhất kèm motif) và 3 (thế cờ).
Tầng 4 (kế hoạch) và 5 (nguyên tắc) thêm ở giai đoạn 4; trước đó trả ``not_implemented``.
Mọi sự kiện đến từ python-chess và biến của Stockfish đã lưu khi phân tích ván; không có câu chữ tự do.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

import chess

from backend.tactics.features import direct_facts, positional_facts
from backend.tactics.motifs import detect_motifs

Depth = Literal["short", "medium", "deep"]
LAYER_ORDER = ("direct", "tactical", "positional", "plan", "principle")
LAYERS_FOR_DEPTH: dict[str, tuple[str, ...]] = {
    "short": ("direct", "tactical"),
    "medium": ("direct", "tactical", "positional", "plan"),
    "deep": LAYER_ORDER,
}
NOT_YET = ("plan", "principle")  # giai đoạn 4


def _line_json(board: chess.Board, pv: Sequence[chess.Move], max_plies: int) -> dict[str, Any]:
    b = board.copy(stack=False)
    uci: list[str] = []
    san: list[str] = []
    for move in pv[:max_plies]:
        if move not in b.legal_moves:
            break
        uci.append(move.uci())
        san.append(b.san(move))
        b.push(move)
    return {"pv_uci": uci, "pv_san": san, "motifs": detect_motifs(board, pv, max_plies=max_plies)}


def tactical_annotation(
    board: chess.Board,
    move: chess.Move,
    *,
    best_pv: Sequence[chess.Move],
    refutation_pv: Sequence[chess.Move],
    max_plies: int,
) -> dict[str, Any]:
    """Biến tốt nhất (của bên đi) và biến phạt nước đã đi (của đối phương), kèm motif — lưu khi phân tích."""
    out: dict[str, Any] = {"best": _line_json(board, best_pv, max_plies), "refutation": None}
    if refutation_pv and (not best_pv or move != best_pv[0]):
        after = board.copy(stack=False)
        after.push(move)
        out["refutation"] = _line_json(after, refutation_pv, max_plies)
    return out


def primary_motif(annotation: dict[str, Any] | None, kind: str | None) -> str | None:
    """Motif chính của một sai lầm: bỏ lỡ đòn thì lấy motif của biến tốt nhất, còn lại ưu tiên biến phạt."""
    if not annotation:
        return None
    best = (annotation.get("best") or {}).get("motifs") or []
    refutation = (annotation.get("refutation") or {}).get("motifs") or []
    order = (best, refutation) if kind == "missed_tactic" else (refutation, best)
    for motifs in order:
        named = [m for m in motifs if not m.startswith("mateIn")]
        if named:
            return str(named[0])
    return None


def explain_move(
    board: chess.Board,
    move: chess.Move,
    *,
    annotation: dict[str, Any] | None,
    depth: Depth,
    mobility_delta: int,
) -> dict[str, Any]:
    """Sự kiện theo tầng cho nước ``move`` của bên đang đi trong ``board``."""
    if move not in board.legal_moves:
        raise ValueError(f"nước không hợp lệ: {move.uci()}")
    wanted = LAYERS_FOR_DEPTH[depth]
    best_uci = ((annotation or {}).get("best") or {}).get("pv_uci") or []
    best_move = chess.Move.from_uci(best_uci[0]) if best_uci else None
    compare = depth == "deep" and best_move is not None and best_move != move

    layers: dict[str, Any] = {}
    if "direct" in wanted:
        layers["direct"] = direct_facts(board, move)
        if compare and best_move is not None:
            layers["direct_best"] = direct_facts(board, best_move)
    if "tactical" in wanted:
        facts: list[dict[str, Any]] = []
        if annotation and annotation.get("refutation"):
            facts.append({"type": "refutation_line", **annotation["refutation"]})
        if annotation and annotation.get("best") and best_move is not None and best_move != move:
            facts.append({"type": "best_line", **annotation["best"]})
        layers["tactical"] = facts
    if "positional" in wanted:
        layers["positional"] = positional_facts(board, move, mobility_delta=mobility_delta)
        if compare and best_move is not None:
            layers["positional_best"] = positional_facts(board, best_move, mobility_delta=mobility_delta)
    for name in NOT_YET:
        if name in wanted:
            layers[name] = {"error": "not_implemented"}

    return {
        "fen": board.fen(),
        "move": {"uci": move.uci(), "san": board.san(move)},
        "best": {"uci": best_move.uci(), "san": board.san(best_move)} if best_move else None,
        "layers": layers,
        "presentation": {
            "order": [layer for layer in LAYER_ORDER if layer in wanted],
            "depth": depth,
            "ask_before_diagnosis": True,
        },
    }
