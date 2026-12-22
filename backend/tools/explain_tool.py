"""Công cụ ``explain_move`` theo Mẫu giải thích một nước đi (docs/coach-rules.md mục 4.1, rules v2).

Mỗi trường ứng với một mục của mẫu; ``presentation.sections`` do backend tính theo độ sâu, loại nước (biến
thể) và trường nào có dữ liệu, nên Claude, chat trong app và thẻ không dùng LLM ra cùng một khung. Trường
không có dữ liệu thì bỏ hẳn. Mọi sự kiện đến từ python-chess và Stockfish (đã lưu, hoặc chạy có giới hạn
thời gian khi chỉ có FEN).
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import chess

from backend.coach.questions import Lang, user_language
from backend.core.errors import AppError
from backend.goals.metrics import PhaseTracker, Score, classify_move, win_probability
from backend.profile import move_notes
from backend.tactics.features import direct_facts, positional_facts
from backend.tactics.motifs import detect_motifs
from backend.tactics.plan import plan_facts, principle_facts
from backend.tools.engine_lines import analyse_position, line_json
from backend.tools.game_facts import load_game, move_number, parse_fen, parse_move

if TYPE_CHECKING:
    from backend.context import AppContext

Depth = Literal["short", "medium", "deep"]
Variant = Literal["mistake", "missed_tactic", "good", "opponent", "theory"]
TEMPLATE = "move_explanation_v1"
SECTIONS_FOR_DEPTH: dict[str, frozenset[int]] = {
    "short": frozenset({0, 1, 3, 4, 9, 10, 11}),
    "medium": frozenset({0, 1, 2, 3, 4, 6, 7, 9, 10, 11}),
    "deep": frozenset(range(12)),
}
SECTIONS_FOR_VARIANT: dict[str, frozenset[int]] = {
    "mistake": frozenset(range(12)),
    "missed_tactic": frozenset(range(12)),
    "good": frozenset({0, 1, 3, 6, 7}),
    "opponent": frozenset({0, 2, 3, 4, 9}),
    "theory": frozenset({0, 1, 6, 7}),
}
BEST_LINES_FOR_DEPTH = {"short": 1, "medium": 2, "deep": 3}
ERROR_CLASSES = ("inaccuracy", "mistake", "blunder")
MINDSET_DIR = Path(__file__).resolve().parent.parent / "coach"


@lru_cache(maxsize=2)
def mindset_text(lang: Lang) -> dict[str, dict[str, str]]:
    data: dict[str, dict[str, str]] = json.loads(
        (MINDSET_DIR / f"mindset_text.{lang}.json").read_text(encoding="utf-8")
    )
    return data


def _pov(wp: float, mover_is_user: bool) -> float:
    return round(wp if mover_is_user else 100.0 - wp, 1)


def sections_for(depth: Depth, variant: Variant, out: dict[str, Any]) -> list[int]:
    """Mục của mẫu sẽ trình bày: giao của độ sâu, biến thể và mục có dữ liệu."""
    layers = out.get("layers", {})
    available = {0, 1}
    checks = {
        2: bool(layers.get("direct")),
        3: bool(layers.get("tactical")),
        4: bool(out.get("best_lines")),
        5: bool(layers.get("comparison")),
        6: bool((layers.get("positional") or {}).get("deltas")),
        7: bool(layers.get("plan")),
        8: bool(layers.get("principle")),
        9: bool(out.get("mindset")),
        10: bool(out.get("training")),
        11: bool(out.get("source")),
    }
    available |= {k for k, ok in checks.items() if ok}
    return sorted(SECTIONS_FOR_DEPTH[depth] & SECTIONS_FOR_VARIANT[variant] & available)


def _prune(out: dict[str, Any], sections: list[int]) -> dict[str, Any]:
    """Bỏ dữ liệu của mục không trình bày (giữ kết quả gọn trong ngân sách token)."""
    keep = set(sections)
    layers = out.get("layers", {})
    for section, key in ((2, "direct"), (3, "tactical"), (5, "comparison"), (6, "positional"), (7, "plan"),
                         (8, "principle")):  # fmt: skip
        if section not in keep:
            layers.pop(key, None)
    for section, key in ((4, "best_lines"), (9, "mindset"), (10, "training"), (11, "source")):
        if section not in keep:
            out.pop(key, None)
    return out


def _line(san: list[str], motifs: list[str], line_plies: int, **extra: Any) -> dict[str, Any]:
    item: dict[str, Any] = {"san": san[:line_plies]}
    if motifs:
        item["motifs"] = motifs
    item.update({k: v for k, v in extra.items() if v is not None})
    return item


def _training(principles: list[dict[str, Any]], motifs: list[str], ply: int | None) -> dict[str, Any]:
    themes: list[str] = []
    for p in principles:
        themes.extend(p.get("puzzle_themes", []))
    themes.extend(m for m in motifs if not m.startswith("mateIn") and m != "mate")
    out: dict[str, Any] = {"puzzle_themes": list(dict.fromkeys(themes))[:4]}
    if ply is not None:
        out["retry_ply"] = ply
    return out if out["puzzle_themes"] or ply is not None else {}


def _mindset(
    label: str | None, confidence: str | None, ann: dict[str, Any], clock_ms: int | None, lang: Lang
) -> dict[str, Any] | None:
    if not label:
        return None
    text = mindset_text(lang).get(label)
    if text is None:
        return None
    evidence: dict[str, Any] = {}
    threat = ann.get("threat") or {}
    refutation = ann.get("refutation") or {}
    if label in ("no_threat_check", "miscalculation") and threat.get("pv_san"):
        evidence["threat_line"] = threat["pv_san"][:3]
    if label in ("no_blunder_check", "greedy") and refutation.get("pv_san"):
        evidence["refutation_first"] = refutation["pv_san"][0]
    if label == "time_panic" and clock_ms is not None:
        evidence["clock_s"] = round(clock_ms / 1000)
    out: dict[str, Any] = {"label": label, "confidence": confidence, **text, "ask_first": True}
    if evidence:
        out["evidence"] = evidence
    return out


def _finish(out: dict[str, Any], depth: Depth, variant: Variant) -> dict[str, Any]:
    sections = sections_for(depth, variant, out)
    out["presentation"] = {"template": TEMPLATE, "sections": sections, "variant": variant, "depth": depth}
    return _prune(out, sections)


# --- theo ván đã phân tích ------------------------------------------------------------------------------


def _lines_from_top(
    top: list[dict[str, Any]], n: int, mover_is_user: bool, ctx: AppContext
) -> list[dict[str, Any]]:
    out = []
    for line in top[:n]:
        wp = win_probability(Score(cp=line["cp"], mate=line["mate"]), ctx.cfg.winprob)
        out.append({"san": line["pv_san"][: ctx.cfg.explain.line_plies], "wp": _pov(wp, mover_is_user)})
    return out


def explain_in_game(ctx: AppContext, game_id: int, ply: int, depth: Depth) -> dict[str, Any]:
    conn, cfg = ctx.conn, ctx.cfg
    game = load_game(conn, game_id)
    board = game.board_before(ply)
    move = game.moves[ply - 1]
    user_move = board.turn == game.user_color
    after = board.copy(stack=False)
    after.push(move)
    a = conn.execute("SELECT * FROM move_analysis WHERE game_id = ? AND ply = ?", (game_id, ply)).fetchone()
    nxt = conn.execute(
        "SELECT * FROM move_analysis WHERE game_id = ? AND ply = ?", (game_id, ply + 1)
    ).fetchone()
    mk = conn.execute("SELECT * FROM mistakes WHERE game_id = ? AND ply = ?", (game_id, ply)).fetchone()
    ann: dict[str, Any] = json.loads(a["motifs"]) if a and a["motifs"] else {}
    line_plies = cfg.explain.line_plies
    left = game.row["left_theory_ply"]

    if not user_move:
        variant: Variant = "opponent"
    elif (mk and mk["kind"] == "missed_tactic") or (a and a["missed_tactic"]):
        variant = "missed_tactic"
    elif a and a["class"] in ERROR_CLASSES:
        variant = "mistake"
    elif left is None or ply < left:
        variant = "theory"
    else:
        variant = "good"

    phase = a["phase"] if a else PhaseTracker(cfg.phases).phase_for(board)
    out: dict[str, Any] = {
        "game_id": game_id,
        "ply": ply,
        "analyzed": a is not None,
        "move": {"san": board.san(move), "uci": move.uci(), "number": move_number(ply)},
        "by": "user" if user_move else "opponent",
        "phase": phase,
    }
    if a:
        out.update(
            {"class": a["class"]},
            wp_before=_pov(a["wp_best"], user_move),
            wp_after=_pov(a["wp_played"], user_move),
        )
    if variant == "theory" and (node := ctx.book.lookup(after)):
        out["opening"] = {"eco": node.eco, "name": node.name}

    best_move = chess.Move.from_uci(a["best_uci"]) if a else None
    refutation = ann.get("refutation") or {}
    best_ann = ann.get("best") or {}
    tactical: dict[str, Any] = {}
    if refutation.get("pv_san"):
        tactical["refutation"] = _line(refutation["pv_san"], refutation.get("motifs") or [], line_plies)
    if variant == "missed_tactic" and best_ann.get("pv_san"):
        tactical["missed"] = _line(best_ann["pv_san"], best_ann.get("motifs") or [], line_plies)
    if variant == "good" and best_move == move and best_ann.get("pv_san"):
        tactical["proof"] = _line(best_ann["pv_san"], best_ann.get("motifs") or [], line_plies)
    motifs = list(dict.fromkeys([*(refutation.get("motifs") or []), *(best_ann.get("motifs") or [])]))
    if motifs:
        out["motifs"] = motifs

    # Mục 4: nước nên đi. Với nước của đối thủ: cách chống tốt nhất cho người dùng (phân tích nước kế tiếp).
    n_lines = BEST_LINES_FOR_DEPTH[depth]
    src, src_board, src_user = (nxt, after, True) if variant == "opponent" else (a, board, user_move)
    best_lines: list[dict[str, Any]] = []
    if src is not None:
        top = json.loads(src["top_lines"] or "[]")
        if top:
            best_lines = _lines_from_top(top, n_lines, src_user, ctx)
        elif chess.Move.from_uci(src["best_uci"]) != (move if src is a else None):
            best_lines = [{"san": [src_board.san(chess.Move.from_uci(src["best_uci"]))],
                           "wp": _pov(src["wp_best"], src_user)}]  # fmt: skip
    if best_lines:
        out["best_lines"] = best_lines

    direct = direct_facts(board, move)
    positional = positional_facts(board, move, mobility_delta=cfg.explain.mobility_delta)
    # Kế hoạch cho người dùng: sau nước tốt nhất (nước của mình) hoặc sau nước của đối thủ.
    if variant == "opponent":
        plan_board, plan_pv = after, _pv(json.loads(nxt["top_lines"] or "[]") if nxt else [])
    elif best_move is not None:
        plan_board = board.copy(stack=False)
        plan_board.push(best_move)
        pv = _pv(json.loads(a["top_lines"] or "[]")) or [
            chess.Move.from_uci(u) for u in best_ann.get("pv_uci", [])
        ]
        plan_pv = pv[1:]
    else:
        plan_board, plan_pv = after, []
    plan = plan_facts(plan_board, game.user_color, plan_pv, endgame=phase == "endgame")
    lang = user_language(conn)
    mindset = None
    if variant in ("mistake", "missed_tactic") and mk is not None:
        mindset = _mindset(mk["mindset"], mk["mindset_confidence"], ann, a["clock_ms"] if a else None, lang)
    elif variant == "opponent":
        mindset = {"question": mindset_text(lang)["no_threat_check"]["question"], "for": "opponent_move"}
    principles = principle_facts(
        variant=variant, motifs=motifs, direct=direct, positional=positional,
        mindset=mk["mindset"] if mk else None,
    )  # fmt: skip
    layers: dict[str, Any] = {"direct": direct, "tactical": tactical, "positional": {"deltas": positional},
                              "plan": plan, "principle": principles}  # fmt: skip
    if depth == "deep" and best_move is not None and best_move != move and user_move:
        layers["comparison"] = {
            "best_direct": direct_facts(board, best_move),
            "best_positional": positional_facts(board, best_move, mobility_delta=cfg.explain.mobility_delta),
        }
    out["layers"] = layers
    if mindset:
        out["mindset"] = mindset
    if variant in ("mistake", "missed_tactic") and (training := _training(principles, motifs, ply)):
        out["training"] = training
    if a:
        out["source"] = {"engine": a["engine_version"], "depth": a["depth"]}
        if a["top_lines"]:
            out["source"]["lines_depth"] = cfg.engine.display_depth
    if note := move_notes.note_at(conn, game_id, ply):
        out["user_note"] = note  # quy tắc T8: ý định người dùng ghi, đối chiếu với biến của engine
    return _finish(out, depth, variant)


def _pv(top: list[dict[str, Any]]) -> list[chess.Move]:
    return [chess.Move.from_uci(u) for u in top[0]["pv_uci"]] if top else []


# --- theo FEN (chạy engine, có giới hạn thời gian) ---------------------------------------------------------


def _number(board: chess.Board) -> str:
    return f"{board.fullmove_number}." + ("" if board.turn == chess.WHITE else "..")


async def explain_fen(ctx: AppContext, fen: str, move_text: str, depth: Depth) -> dict[str, Any]:
    cfg = ctx.cfg
    board = parse_fen(fen)
    move = parse_move(board, move_text)
    after = board.copy(stack=False)
    after.push(move)
    lines = await analyse_position(ctx, board, BEST_LINES_FOR_DEPTH[depth])
    if not lines:
        raise AppError("engine_unavailable", "Stockfish không trả kết quả cho thế cờ này")
    best = lines[0]
    wp_best = win_probability(best.score, cfg.winprob)
    same = next((ln for ln in lines if ln.move == move), None)
    reply: list[chess.Move] = []
    if same is not None:
        score_played = same.score
    elif after.is_game_over():
        score_played = Score(mate=1) if after.is_checkmate() else Score(cp=0)
    else:
        after_lines = await analyse_position(ctx, after, 1)
        score_played = after_lines[0].score.flipped()
        reply = list(after_lines[0].pv)
    wp_played = win_probability(score_played, cfg.winprob)
    cls = classify_move(played_is_best=move == best.move, wp_best=wp_best, wp_played=wp_played,
                        cfg=cfg.classification)  # fmt: skip
    variant: Variant = "mistake" if cls in ERROR_CLASSES else "good"
    line_plies = cfg.explain.line_plies
    phase = PhaseTracker(cfg.phases).phase_for(board)
    out: dict[str, Any] = {
        "fen": fen,
        "move": {"san": board.san(move), "uci": move.uci(), "number": _number(board)},
        "phase": phase, "class": cls, "wp_before": round(wp_best, 1), "wp_after": round(wp_played, 1),
        "pov": "side_to_move",
    }  # fmt: skip
    tactical: dict[str, Any] = {}
    motifs: list[str] = []
    if reply:
        ref = line_json(after, reply, score_played.flipped(), ctx, max_plies=line_plies)
        ref_motifs = detect_motifs(after, reply, max_plies=line_plies)
        tactical["refutation"] = _line(ref["san"], ref_motifs, line_plies)
        motifs.extend(ref_motifs)
    if variant == "good" and move == best.move:
        proof_motifs = detect_motifs(board, best.pv, max_plies=line_plies)
        if proof_motifs:
            tactical["proof"] = _line(line_json(board, best.pv, best.score, ctx, max_plies=line_plies)["san"],
                                      proof_motifs, line_plies)  # fmt: skip
            motifs.extend(proof_motifs)
    if motifs:
        out["motifs"] = list(dict.fromkeys(motifs))
    best_lines = [
        {
            k: v
            for k, v in line_json(board, ln.pv, ln.score, ctx, max_plies=line_plies).items()
            if k in ("san", "wp")
        }
        for ln in lines
    ]
    if move != best.move:
        out["best_lines"] = best_lines
    direct = direct_facts(board, move)
    positional = positional_facts(board, move, mobility_delta=cfg.explain.mobility_delta)
    plan_board = board.copy(stack=False)
    if best.move is not None:
        plan_board.push(best.move)
    plan = plan_facts(plan_board, board.turn, list(best.pv[1:]), endgame=phase == "endgame")
    principles = principle_facts(
        variant=variant, motifs=motifs, direct=direct, positional=positional, mindset=None
    )
    layers: dict[str, Any] = {"direct": direct, "tactical": tactical, "positional": {"deltas": positional},
                              "plan": plan, "principle": principles}  # fmt: skip
    if depth == "deep" and best.move is not None and best.move != move:
        layers["comparison"] = {
            "best_direct": direct_facts(board, best.move),
            "best_positional": positional_facts(board, best.move, mobility_delta=cfg.explain.mobility_delta),
        }
    out["layers"] = layers
    if variant == "mistake" and (training := _training(principles, motifs, None)):
        out["training"] = training
    out["source"] = {
        "engine": ctx.engine_bg.version,
        "depth": best.depth,
        "time_limit_s": cfg.tools.engine_time_s,
    }
    return _finish(out, depth, variant)
