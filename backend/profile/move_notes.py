"""Ghi chú nước đi của người dùng (mục đích, mức tự tin, suy nghĩ) và phần tổng hợp với ``move_analysis``.

Nhận định dùng quy tắc cố định và ngưỡng ``[notes]`` trong config; chi tiết ở ``docs/technical-design.md``,
mục Ghi chú nước đi. Nội dung ``text`` không được ghi vào log.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from typing import Any, Literal, get_args

from backend.core.config import AppConfig
from backend.core.errors import AppError
from backend.db.database import utcnow
from backend.goals.skills import window_game_ids
from backend.profile.mindset import effective_label

Intent = Literal[
    "attack", "defense", "tactic", "plan", "development", "prophylaxis", "trade", "time_pressure", "other"
]
Confidence = Literal["sure", "unsure", "guess"]
INTENTS: tuple[str, ...] = get_args(Intent)
CONFIDENCES: tuple[str, ...] = get_args(Confidence)

INTENT_THEMES: dict[str, list[str]] = {
    "attack": ["attackingF2F7", "kingsideAttack", "sacrifice"],
    "defense": ["defensiveMove"],
    "tactic": ["fork", "pin", "discoveredAttack"],
    "development": ["opening"],
    "prophylaxis": ["defensiveMove", "quietMove"],
    "trade": ["endgame"],
    "time_pressure": ["short"],
}
ERRORS = ("mistake", "blunder")
GOOD = ("best", "good")
RECENT = 10


def _note_json(r: sqlite3.Row) -> dict[str, Any]:
    return {
        "ply": r["ply"],
        "intent": r["intent"],
        "confidence": r["confidence"],
        "text": r["text"],
        "updated_at": r["updated_at"],
    }


def list_notes(conn: sqlite3.Connection, game_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT ply, intent, confidence, text, updated_at FROM move_notes WHERE game_id = ? ORDER BY ply",
        (game_id,),
    )
    return [_note_json(r) for r in rows]


def note_at(conn: sqlite3.Connection, game_id: int, ply: int) -> dict[str, Any] | None:
    """Ghi chú ở một nước (cho công cụ của Claude); None nếu không có."""
    r = conn.execute(
        "SELECT ply, intent, confidence, text, updated_at FROM move_notes WHERE game_id = ? AND ply = ?",
        (game_id, ply),
    ).fetchone()
    if r is None:
        return None
    return {k: v for k, v in _note_json(r).items() if k not in ("ply", "updated_at") and v}


def save_note(
    conn: sqlite3.Connection,
    cfg: AppConfig,
    game_id: int,
    ply: int,
    *,
    intent: str | None,
    confidence: str | None,
    text: str | None,
) -> dict[str, Any]:
    """Ghi (hoặc ghi đè) ghi chú cho nước thứ ``ply``; chỉ nhận nước của người dùng."""
    body = (text or "").strip()
    if len(body) > cfg.notes.max_text_chars:
        raise AppError("invalid_params", f"Ghi chú dài quá {cfg.notes.max_text_chars} ký tự", status=422)
    if not (intent or confidence or body):
        raise AppError("invalid_params", "Ghi chú trống: cần mục đích, mức tự tin hoặc nội dung", status=422)
    if conn.execute("SELECT 1 FROM games WHERE id = ?", (game_id,)).fetchone() is None:
        raise AppError("game_not_found", f"Không có ván #{game_id}", status=404)
    move = conn.execute(
        "SELECT is_user_move FROM move_analysis WHERE game_id = ? AND ply = ?", (game_id, ply)
    ).fetchone()
    if move is None or not move["is_user_move"]:
        raise AppError(
            "not_user_move", f"Nước {ply} không phải nước của bạn trong ván #{game_id}", status=422
        )
    now = utcnow()
    conn.execute(
        "INSERT INTO move_notes (game_id, ply, intent, confidence, text, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT(game_id, ply) DO UPDATE SET intent = excluded.intent, confidence = excluded.confidence,"
        " text = excluded.text, updated_at = excluded.updated_at",
        (game_id, ply, intent, confidence, body, now, now),
    )
    row = conn.execute(
        "SELECT ply, intent, confidence, text, updated_at FROM move_notes WHERE game_id = ? AND ply = ?",
        (game_id, ply),
    ).fetchone()
    return _note_json(row)


def delete_note(conn: sqlite3.Connection, game_id: int, ply: int) -> bool:
    cur = conn.execute("DELETE FROM move_notes WHERE game_id = ? AND ply = ?", (game_id, ply))
    return cur.rowcount > 0


# --- tổng hợp ---------------------------------------------------------------------------------------------


def _group(rows: list[sqlite3.Row], key: str, values: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    from backend.profile.overview import move_accuracy  # tránh import vòng (overview dùng module này)

    out: dict[str, dict[str, Any]] = {}
    for v in values:
        sel = [r for r in rows if r[key] == v and r["class"] is not None]
        if not sel:
            continue
        out[v] = {
            "n": len(sel),
            "accuracy": round(sum(move_accuracy(float(r["wp_drop"] or 0)) for r in sel) / len(sel), 1),
            "error_rate": round(sum(r["class"] in ERRORS for r in sel) / len(sel), 3),
            "good_rate": round(sum(r["class"] in GOOD for r in sel) / len(sel), 3),
        }
    return out


def summary(
    conn: sqlite3.Connection,
    cfg: AppConfig,
    *,
    platform: str = "all",
    time_class: str | None = None,
    size: int = 1_000_000,
) -> dict[str, Any]:
    """Tổng hợp ghi chú trong cửa sổ ván (cùng bộ lọc trang Hồ sơ; ``time_class`` None = mọi thể thức)."""
    nc = cfg.notes
    if time_class is None:
        ids = [
            int(r[0])
            for r in conn.execute(
                "SELECT id FROM games WHERE counts_for_metrics = 1 AND analysis_status = 'done'"
                + ("" if platform == "all" else " AND platform = ?")
                + " ORDER BY played_at DESC LIMIT ?",
                (size,) if platform == "all" else (platform, size),
            )
        ]
    else:
        ids = window_game_ids(conn, platform=platform, time_class=time_class, size=size)
    marks = ",".join("?" * len(ids)) or "NULL"
    rows = conn.execute(
        "SELECT n.game_id, n.ply, n.intent, n.confidence, n.text, n.updated_at, a.class, a.wp_drop,"
        " m.mindset, m.mindset_feedback, m.mindset_user_label"
        " FROM move_notes n"
        " LEFT JOIN move_analysis a ON a.game_id = n.game_id AND a.ply = n.ply"
        " LEFT JOIN mistakes m ON m.game_id = n.game_id AND m.ply = n.ply"
        f" WHERE n.game_id IN ({marks}) ORDER BY n.updated_at DESC",
        ids,
    ).fetchall()

    by_intent = _group(rows, "intent", INTENTS)
    by_conf = _group(rows, "confidence", CONFIDENCES)
    with_intent = [r for r in rows if r["intent"]]
    shares = {i: round(c / len(with_intent), 3) for i, c in Counter(r["intent"] for r in with_intent).items()}
    dominant = max(shares, key=lambda i: shares[i]) if shares else None
    if dominant is not None and (shares[dominant] < nc.style_share or len(with_intent) < nc.min_notes):
        dominant = None

    insights: list[dict[str, Any]] = []
    for intent, g in by_intent.items():
        if g["n"] >= nc.min_notes and g["error_rate"] >= nc.risky_error_rate:
            insights.append(
                {
                    "kind": "risky_intent",
                    "intent": intent,
                    "n": g["n"],
                    "value": g["error_rate"],
                    "puzzle_themes": INTENT_THEMES.get(intent, []),
                }
            )
    sure = by_conf.get("sure")
    if sure and sure["n"] >= nc.min_notes and sure["error_rate"] >= nc.overconfident_rate:
        insights.append(
            {
                "kind": "overconfident",
                "label": "no_blunder_check",
                "n": sure["n"],
                "value": sure["error_rate"],
                "puzzle_themes": ["hangingPiece"],
            }
        )
    doubtful = [r for r in rows if r["confidence"] in ("unsure", "guess") and r["class"] is not None]
    if len(doubtful) >= nc.min_notes:
        good = sum(r["class"] in GOOD for r in doubtful) / len(doubtful)
        if good >= nc.underconfident_good_rate:
            insights.append({"kind": "underconfident", "n": len(doubtful), "value": round(good, 3)})
    pairs: Counter[tuple[str, str]] = Counter()
    for r in rows:
        label = effective_label(r) if r["mindset"] or r["mindset_user_label"] else None
        if r["intent"] and label and r["class"] in ERRORS:
            pairs[(r["intent"], label)] += 1
    for (intent, label), n in pairs.most_common():
        if n >= nc.min_notes:
            insights.append({"kind": "mindset_link", "intent": intent, "label": label, "n": n, "value": n})

    recent = [
        {
            "game_id": r["game_id"],
            "ply": r["ply"],
            "class": r["class"],
            "intent": r["intent"],
            "confidence": r["confidence"],
            "text": r["text"],
        }
        for r in rows
        if r["text"]
    ][:RECENT]
    return {
        "count": len(rows),
        "min_notes": nc.min_notes,
        "by_intent": by_intent,
        "by_confidence": by_conf,
        "style": {"shares": shares, "dominant": dominant},
        "insights": insights,
        "recent": recent,
    }
