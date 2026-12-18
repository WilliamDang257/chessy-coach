"""Hồ sơ tư duy, phản hồi nhãn và chế độ luyện tư duy (M9).

- **Nhãn hiệu lực** của một sai lầm: người dùng chọn lại (``relabel``) thì dùng nhãn đó; bác bỏ (``reject``)
  thì không tính; còn lại dùng nhãn do quy tắc gắn (xác nhận ``confirm`` được đếm riêng).
- **Bằng chứng** của một nhãn = số sai lầm mang nhãn đó trong ``mindset.profile_games`` ván gần nhất
  + ``mindset.drill_weight`` × số bước sai tương ứng trong chế độ luyện tư duy (không thấy đe dọa ->
  ``no_threat_check``; không có nước tốt trong các nước ứng viên -> ``no_cct``; kiểm tra an toàn sai ->
  ``no_blunder_check``). Chỉ nêu thói quen khi bằng chứng >= ``mindset.profile_min_count``.
- **Chế độ luyện tư duy** chấm từng bước bằng dữ liệu đã tính lúc phân tích ván (đe dọa khi bỏ lượt, các
  biến tốt nhất, biến phạt của nước đã đi); không gọi engine, bước nào thiếu dữ liệu thì không chấm.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from typing import Any, Literal

import chess

from backend.core.config import AppConfig
from backend.core.errors import AppError
from backend.db.database import utcnow
from backend.goals.metrics import Score, win_probability
from backend.profile.cards import answer_card
from backend.tactics.mindset import LABELS

Verdict = Literal["confirm", "reject", "relabel"]

# Nhãn -> chủ đề puzzle gợi ý (None: puzzle không hợp, nên xem lại ván).
LABEL_THEMES: dict[str, list[str] | None] = {
    "no_threat_check": ["defensiveMove"],
    "no_blunder_check": ["hangingPiece"],
    "no_cct": [],
    "rushed": ["long"],
    "greedy": ["sacrifice"],
    "no_plan": None,
    "let_go": ["advantage"],
    "time_panic": ["short"],
    "miscalculation": ["long"],
}
DRILL_LABELS = {"threat_ok": "no_threat_check", "candidates_ok": "no_cct", "safety_ok": "no_blunder_check"}


# --- phản hồi nhãn ------------------------------------------------------------------------------------------


def set_feedback(
    conn: sqlite3.Connection, mistake_id: int, *, verdict: Verdict | None, label: str | None, note: str | None
) -> dict[str, Any]:
    """Người dùng xác nhận, bác bỏ hoặc chọn lại nhãn (``verdict = None`` xóa phản hồi)."""
    row = conn.execute("SELECT id FROM mistakes WHERE id = ?", (mistake_id,)).fetchone()
    if row is None:
        raise AppError("mistake_not_found", f"Không có sai lầm #{mistake_id}", status=404)
    if verdict == "relabel" and label not in LABELS:
        raise AppError(
            "invalid_label", f"Nhãn không hợp lệ: {label}", details={"label": label, "allowed": list(LABELS)}
        )
    conn.execute(
        "UPDATE mistakes SET mindset_feedback = ?, mindset_user_label = ?, mindset_user_note = ? WHERE id"
        " = ?",
        (verdict, label if verdict == "relabel" else None, note or None, mistake_id),
    )
    r = conn.execute(
        "SELECT id, mindset, mindset_feedback, mindset_user_label, mindset_user_note FROM mistakes WHERE"
        " id = ?",
        (mistake_id,),
    ).fetchone()
    return dict(r)


def effective_label(row: sqlite3.Row) -> str | None:
    if row["mindset_feedback"] == "reject":
        return None
    if row["mindset_feedback"] == "relabel":
        return str(row["mindset_user_label"]) if row["mindset_user_label"] else None
    return str(row["mindset"]) if row["mindset"] else None


# --- hồ sơ tư duy -----------------------------------------------------------------------------------------


def profile(conn: sqlite3.Connection, cfg: AppConfig) -> dict[str, Any]:
    mc = cfg.mindset
    ids = [
        r[0]
        for r in conn.execute(
            "SELECT id FROM games WHERE analysis_status = 'done' AND counts_for_metrics = 1"
            " ORDER BY played_at DESC LIMIT ?",
            (mc.profile_games,),
        )
    ]
    marks = ",".join("?" * len(ids)) or "NULL"
    rows = conn.execute(
        "SELECT mindset, mindset_feedback, mindset_user_label FROM mistakes"
        f" WHERE game_id IN ({marks}) AND kind != 'inaccuracy'",
        ids,
    ).fetchall()
    from_games: Counter[str] = Counter()
    confirmed: Counter[str] = Counter()
    rejected: Counter[str] = Counter()
    relabelled: Counter[str] = Counter()  # nhãn quy tắc bị người dùng thay
    for r in rows:
        label = effective_label(r)
        if label:
            from_games[label] += 1
        if r["mindset"]:
            if r["mindset_feedback"] == "confirm":
                confirmed[r["mindset"]] += 1
            elif r["mindset_feedback"] == "reject":
                rejected[r["mindset"]] += 1
            elif r["mindset_feedback"] == "relabel":
                relabelled[r["mindset"]] += 1
    drills = drill_stats(conn)
    evidence = {
        label: from_games[label] + mc.drill_weight * drills["failures"].get(label, 0) for label in LABELS
    }
    total = sum(evidence.values())
    labels = [
        {
            "label": label,
            "from_games": from_games[label],
            "drill_failures": drills["failures"].get(label, 0),
            "evidence": round(evidence[label], 1),
            "share": round(evidence[label] / total, 3) if total else 0.0,
            "enough": evidence[label] >= mc.profile_min_count,
            "puzzle_themes": LABEL_THEMES.get(label),
        }
        for label in sorted(LABELS, key=lambda x: -evidence[x])
        if evidence[label] > 0
    ]
    feedback = []
    for label in LABELS:
        answered = confirmed[label] + rejected[label] + relabelled[label]
        if answered:
            wrong = rejected[label] + relabelled[label]
            feedback.append(
                {
                    "label": label,
                    "confirmed": confirmed[label],
                    "rejected": rejected[label],
                    "relabelled": relabelled[label],
                    "wrong_rate": round(wrong / answered, 3),
                }
            )
    return {
        "games": len(ids),
        "mistakes": len(rows),
        "labelled": sum(from_games.values()),
        "min_count": mc.profile_min_count,
        "labels": labels,
        "rule_feedback": feedback,
        "drills": {k: v for k, v in drills.items() if k != "failures"},
    }


def drill_stats(conn: sqlite3.Connection) -> dict[str, Any]:
    out: dict[str, Any] = {"count": 0, "failures": {}}
    row = conn.execute("SELECT COUNT(*) FROM mindset_drills").fetchone()
    out["count"] = row[0]
    for col, label in (*DRILL_LABELS.items(), ("move_ok", None)):
        ok, n = conn.execute(
            f"SELECT COALESCE(SUM({col}), 0), COUNT({col}) FROM mindset_drills WHERE {col} IS NOT NULL"
        ).fetchone()
        out[col.removesuffix("_ok")] = {"ok": ok, "total": n}
        if label:
            out["failures"][label] = n - ok
    return out


# --- chế độ luyện tư duy ------------------------------------------------------------------------------------


def _san(board: chess.Board, uci: str | None) -> str | None:
    if not uci:
        return None
    try:
        move = chess.Move.from_uci(uci)
        return board.san(move) if board.is_legal(move) else uci
    except ValueError:
        return uci


def drill_facts(conn: sqlite3.Connection, cfg: AppConfig, card: sqlite3.Row) -> dict[str, Any]:
    """Đáp án từng bước của thẻ sai lầm, từ phân tích đã lưu."""
    a = conn.execute(
        "SELECT * FROM move_analysis WHERE game_id = ? AND ply = ?", (card["game_id"], card["ply"])
    ).fetchone()
    if a is None:
        raise AppError("drill_unavailable", "Thẻ này chưa có phân tích để luyện tư duy", status=409)
    motifs = json.loads(a["motifs"]) if a["motifs"] else {}
    threat = motifs.get("threat")
    threat_uci = (
        threat["pv_uci"][0]
        if threat and threat.get("pv_uci") and threat.get("wp_loss", 0) >= cfg.mindset.threat_wp
        else None
    )
    good = {a["best_uci"]}
    for line in json.loads(a["top_lines"]) if a["top_lines"] else []:
        if line.get("pv_uci"):
            wp = win_probability(Score(cp=line.get("cp"), mate=line.get("mate")), cfg.winprob)
            if a["wp_best"] - wp < cfg.classification.inaccuracy:
                good.add(line["pv_uci"][0])
    refutation = motifs.get("refutation") or {}
    return {
        "threat": threat_uci,
        "threat_known": "threat" in motifs,  # phân tích bản cũ không có khóa này
        "good": sorted(good),
        "best": a["best_uci"],
        "played": a["move_uci"],
        "refutation": (refutation.get("pv_uci") or [None])[0],
    }


def _same_target(user: str | None, expected: str | None) -> bool:
    """Mũi tên người dùng vẽ khớp đe dọa/đòn đáp nếu cùng ô đích (ô xuất phát có thể vẽ lệch)."""
    if user is None or expected is None:
        return user is None and expected is None
    return user[2:4] == expected[2:4]


def grade_drill(
    conn: sqlite3.Connection,
    cfg: AppConfig,
    card_id: int,
    *,
    threat: str | None,
    candidates: list[str],
    move: str,
    safety: str | None,
    seconds: float | None = None,
) -> dict[str, Any]:
    card = conn.execute("SELECT * FROM review_cards WHERE id = ?", (card_id,)).fetchone()
    if card is None:
        raise AppError("card_not_found", f"Không có thẻ ôn #{card_id}", status=404)
    if card["kind"] != "mistake" or card["game_id"] is None:
        raise AppError(
            "drill_unavailable", "Chế độ luyện tư duy chỉ dành cho thẻ từ sai lầm của bạn", status=409
        )
    facts = drill_facts(conn, cfg, card)
    board = chess.Board(card["fen"])
    good = set(facts["good"])
    threat_ok = _same_target(threat, facts["threat"]) if facts["threat_known"] else None
    candidates_ok = bool(good & set(candidates))
    move_ok = move in good
    if move_ok:
        expected_reply: str | None = None
        safety_ok: bool | None = safety is None
    elif move == facts["played"] and facts["refutation"]:
        expected_reply = facts["refutation"]
        safety_ok = _same_target(safety, expected_reply)
    else:
        expected_reply, safety_ok = None, None  # nước khác: không có dữ liệu engine để chấm
    after = board.copy()
    try:
        after.push(chess.Move.from_uci(move))
    except ValueError, AssertionError:
        raise AppError("invalid_move", f"Nước không hợp lệ: {move}") from None
    answers = {"threat": threat, "candidates": candidates, "move": move, "safety": safety}
    with conn:
        conn.execute(
            "INSERT INTO mindset_drills (card_id, game_id, ply, drilled_at, threat_ok, candidates_ok,"
            " move_ok,"
            " safety_ok, answers) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                card_id,
                card["game_id"],
                card["ply"],
                utcnow(),
                None if threat_ok is None else int(threat_ok),
                int(candidates_ok),
                int(move_ok),
                None if safety_ok is None else int(safety_ok),
                json.dumps(answers),
            ),
        )
    result = answer_card(conn, cfg.review, card_id, correct=move_ok, seconds=seconds)
    threat_board = board.copy()
    threat_board.turn = not threat_board.turn
    threat_board.ep_square = None
    return {
        "steps": {
            "threat": {
                "ok": threat_ok,
                "expected": facts["threat"],
                "expected_san": _san(threat_board, facts["threat"]),
            },
            "candidates": {
                "ok": candidates_ok,
                "good": facts["good"],
                "good_san": [_san(board, u) for u in facts["good"]],
            },
            "move": {"ok": move_ok, "best": facts["best"], "best_san": _san(board, facts["best"])},
            "safety": {
                "ok": safety_ok,
                "expected": expected_reply,
                "expected_san": _san(after, expected_reply),
            },
        },
        "card": result,
    }
