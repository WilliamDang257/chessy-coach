"""Game digest: bản tóm tắt gọn của một ván đã phân tích, nguồn cho công cụ ``get_game``.

Gồm khai cuộc, diễn biến điểm (lấy mẫu), bước ngoặt, mức mất xác suất thắng theo giai đoạn và các dấu hiệu
dùng để chọn câu hỏi gợi ý. Tính từ ``move_analysis`` đã lưu (không gọi engine), lưu ở ``game_digests``;
phân tích lại ván thì bản cũ bị xóa (``save_analysis``) và tính lại khi cần.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

import chess

from backend.core.config import AppConfig
from backend.db.database import utcnow
from backend.goals.metrics import initial_time_ms
from backend.tools.game_facts import LoadedGame, load_game, move_number

DIGEST_VERSION = 1
PHASES = ("opening", "middlegame", "endgame")


def _user_cp(a: sqlite3.Row, cap: int) -> int:
    """Điểm sau nước đã đi, góc nhìn người dùng, chặn ở ±cap (chiếu hết = ±cap)."""
    mate = a["mate_played"]
    if mate is not None:
        # mate = 0 (đã chiếu hết) không mang dấu sau khi lật góc nhìn: lấy dấu theo xác suất thắng
        winning = mate > 0 or (mate == 0 and a["wp_played"] > 50)
        cp = cap if winning else -cap
    else:
        cp = max(-cap, min(cap, a["cp_played"] or 0))
    # điểm lưu theo góc nhìn bên vừa đi nước
    return cp if a["is_user_move"] else -cp


def _user_wp(a: sqlite3.Row) -> float:
    return float(a["wp_played"] if a["is_user_move"] else 100 - a["wp_played"])


def build_digest(conn: sqlite3.Connection, cfg: AppConfig, game: LoadedGame) -> dict[str, Any]:
    row = game.row
    user_white = row["color"] == "white"
    digest: dict[str, Any] = {
        "game_id": row["id"],
        "platform": row["platform"],
        "played_at": row["played_at"],
        "result": row["result"],
        "termination": row["termination"],
        "color": row["color"],
        "time_class": row["time_class"],
        "time_control": game.headers.get("TimeControl"),
        "players": {
            "user": {"name": row["white_name"] if user_white else row["black_name"], "elo": row["user_elo"]},
            "opponent": {
                "name": row["black_name"] if user_white else row["white_name"],
                "elo": row["opp_elo"],
            },
        },
        "opening": {
            "eco": row["eco"],
            "name": row["opening_name"],
            "left_theory_at_ply": row["left_theory_ply"],
        },
        "plies": len(game.moves),
        "analysis_status": row["analysis_status"],
    }
    rows = conn.execute("SELECT * FROM move_analysis WHERE game_id = ? ORDER BY ply", (row["id"],)).fetchall()
    if not rows:
        return digest
    d = cfg.digest
    sans = game.sans()
    boards: dict[int, chess.Board] = {}

    def best_san(ply: int, uci: str) -> str:
        if ply not in boards:
            boards[ply] = game.board_before(ply)
        return boards[ply].san(chess.Move.from_uci(uci))

    errors = [a for a in rows if a["class"] in ("mistake", "blunder")]
    turning = sorted(errors, key=lambda a: (-a["wp_drop"], a["ply"]))[: d.turning_points]
    motifs = {
        m["ply"]: m["motif"]
        for m in conn.execute("SELECT ply, motif FROM mistakes WHERE game_id = ?", (row["id"],))
        if m["motif"]
    }
    digest["turning_points"] = [
        {
            "ply": a["ply"],
            "number": move_number(a["ply"]),
            "by": "user" if a["is_user_move"] else "opponent",
            "san": sans[a["ply"] - 1],
            "best_san": best_san(a["ply"], a["best_uci"]),
            "phase": a["phase"],
            "class": a["class"],
            "wp_drop": round(a["wp_drop"], 1),
            **({"motif": motifs[a["ply"]]} if a["ply"] in motifs else {}),
        }
        for a in sorted(turning, key=lambda a: a["ply"])
    ]
    keep = {a["ply"] for a in turning} | {rows[-1]["ply"]}
    digest["eval_curve"] = [
        [a["ply"], _user_cp(a, d.curve_cap_cp)]
        for a in rows
        if a["ply"] % d.curve_step_plies == 0 or a["ply"] in keep
    ]
    loss = dict.fromkeys(PHASES, 0.0)
    for a in rows:
        if a["is_user_move"]:
            loss[a["phase"]] += a["wp_drop"]
    digest["user_wp_loss_by_phase"] = {k: round(v, 1) for k, v in loss.items()}
    digest["weakest_phase"] = max(PHASES, key=lambda p: loss[p]) if any(loss.values()) else None
    best = max(rows, key=_user_wp)
    digest["user_best_position"] = {"ply": best["ply"], "number": move_number(best["ply"]),
                                    "user_win_pct": round(_user_wp(best), 1)}  # fmt: skip

    user_errors = [a for a in errors if a["is_user_move"]]
    signals: dict[str, Any] = {}
    if user_errors:
        worst = max(user_errors, key=lambda a: a["wp_drop"])
        signals["worst_mistake"] = {
            "ply": worst["ply"],
            "number": move_number(worst["ply"]),
            "san": sans[worst["ply"] - 1],
            "best_san": best_san(worst["ply"], worst["best_uci"]),
        }
    missed = [a for a in rows if a["is_user_move"] and a["missed_tactic"]]
    if missed:
        m = max(missed, key=lambda a: a["wp_drop"])
        signals["missed_tactic"] = {"ply": m["ply"], "number": move_number(m["ply"])}
    initial = initial_time_ms(game.headers.get("TimeControl"))
    if initial:
        limit = initial * cfg.metrics.low_time_fraction
        low = [a["ply"] for a in user_errors if a["clock_ms"] is not None and a["clock_ms"] < limit]
        if low:
            signals["low_time_errors"] = low
    if row["result"] == "loss" and row["termination"] == "timeout":
        signals["lost_on_time"] = True
    signals["user_motifs"] = sorted({motifs[a["ply"]] for a in user_errors if a["ply"] in motifs})
    digest["signals"] = signals
    return digest


def get_digest(conn: sqlite3.Connection, cfg: AppConfig, game_id: int) -> dict[str, Any]:
    """Digest đã lưu, hoặc tính và lưu (chỉ lưu khi ván đã phân tích xong)."""
    cached = conn.execute(
        "SELECT digest FROM game_digests WHERE game_id = ? AND version = ?", (game_id, DIGEST_VERSION)
    ).fetchone()
    if cached:
        result: dict[str, Any] = json.loads(cached["digest"])
        return result
    game = load_game(conn, game_id)
    digest = build_digest(conn, cfg, game)
    if game.row["analysis_status"] == "done":
        conn.execute(
            "INSERT INTO game_digests (game_id, version, digest, created_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (game_id) DO UPDATE SET version = excluded.version, digest = excluded.digest,"
            " created_at = excluded.created_at",
            (game_id, DIGEST_VERSION, json.dumps(digest, ensure_ascii=False), utcnow()),
        )
    return digest
