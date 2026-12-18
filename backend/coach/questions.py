"""Câu hỏi gợi ý cho một ván (docs/Chess_coach_app_description.md, "Câu hỏi gợi ý trong mỗi phiên").

Chọn từ ngân hàng câu hỏi theo dấu hiệu trong game digest: luôn có câu tổng quan (đầu) và luyện tập (cuối),
ở giữa theo thứ tự ưu tiên; bỏ câu đã hỏi (``session_notes.asked_questions``). Mã câu hỏi ổn định
(ví dụ ``mistake:6``) để đánh dấu đã hỏi.
"""

from __future__ import annotations

import json
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from backend.core.config import AppConfig
from backend.tools.game_facts import move_number

BANK_DIR = Path(__file__).parent
Lang = Literal["vi", "en"]


@lru_cache(maxsize=2)
def bank(lang: Lang) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((BANK_DIR / f"question_bank.{lang}.json").read_text(encoding="utf-8"))
    return data


def user_language(conn: sqlite3.Connection) -> Lang:
    row = conn.execute("SELECT value FROM settings WHERE key = 'language'").fetchone()
    return "en" if row and json.loads(row["value"]) == "en" else "vi"


def asked_ids(conn: sqlite3.Connection, game_id: int) -> set[str]:
    out: set[str] = set()
    for r in conn.execute("SELECT asked_questions FROM session_notes WHERE game_id = ?", (game_id,)):
        out.update(json.loads(r["asked_questions"]))
    return out


def _repeat_motif(conn: sqlite3.Connection, game_id: int, motifs: list[str]) -> str | None:
    """Motif sai của ván này đã gặp trong ván khác (nhiều lần nhất)."""
    best, count = None, 0
    for motif in motifs:
        n = conn.execute(
            "SELECT COUNT(*) FROM mistakes WHERE motif = ? AND game_id != ?", (motif, game_id)
        ).fetchone()[0]
        if n > count:
            best, count = motif, n
    return best


def candidates(
    conn: sqlite3.Connection, cfg: AppConfig, digest: dict[str, Any]
) -> list[tuple[str, str, dict[str, Any], int | None]]:
    """(mã, mẫu, tham số, ply) theo thứ tự ưu tiên, chưa lọc câu đã hỏi."""
    out: list[tuple[str, str, dict[str, Any], int | None]] = []
    signals: dict[str, Any] = digest.get("signals") or {}
    if worst := signals.get("worst_mistake"):
        out.append((f"mistake:{worst['ply']}", "mistake", worst, worst["ply"]))
    if missed := signals.get("missed_tactic"):
        out.append((f"missed:{missed['ply']}", "missed", missed, missed["ply"]))
    opening = digest.get("opening") or {}
    left = opening.get("left_theory_at_ply")
    if left and opening.get("name") and left <= cfg.digest.opening_question_ply:
        out.append(
            (f"opening:{left}", "opening", {"opening": opening["name"], "number": move_number(left)}, left)
        )
    if digest.get("weakest_phase") == "middlegame":
        out.append(("middlegame", "middlegame", {}, None))
    best = digest.get("user_best_position")
    if best and best["user_win_pct"] >= cfg.metrics.conversion_wp and digest.get("result") != "win":
        out.append((f"endgame:{best['ply']}", "endgame", best, best["ply"]))
    if signals.get("low_time_errors") or signals.get("lost_on_time"):
        out.append(("time", "time", {}, None))
    if motif := _repeat_motif(conn, digest["game_id"], signals.get("user_motifs") or []):
        out.append((f"repeat:{motif}", "repeat", {"motif": motif}, None))
    return out


def suggested_questions(
    conn: sqlite3.Connection, cfg: AppConfig, digest: dict[str, Any], lang: Lang
) -> list[dict[str, Any]]:
    if digest.get("analysis_status") != "done":
        return []
    b = bank(lang)
    asked = asked_ids(conn, digest["game_id"])
    chosen: list[tuple[str, str, dict[str, Any], int | None]] = [
        ("overview", "overview", {"outcome": b["outcome"][digest["result"]]}, None)
    ]
    middle = [c for c in candidates(conn, cfg, digest) if c[0] not in asked]
    chosen += middle[: max(0, cfg.digest.questions_max - 2)]
    chosen.append(("training", "training", {}, None))
    return [
        {"id": qid, "ply": ply, "text": b["questions"][template].format(**params)}
        for qid, template, params, ply in chosen
        if qid not in asked or qid in ("overview", "training")
    ]
