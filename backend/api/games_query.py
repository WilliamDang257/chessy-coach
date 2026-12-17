"""Đọc dữ liệu ván cho API (danh sách, chi tiết kèm phân tích từng nước và sai lầm).

Điểm trong response tính từ góc nhìn người dùng (docs/technical-design.md, Hợp đồng API).
"""

from __future__ import annotations

import io
import json
import sqlite3
from typing import Any

import chess
import chess.pgn

GAME_FIELDS = (
    "id, platform, platform_game_id, source, played_at, time_class, color, result, termination, eco,"
    " opening_name, white_name, black_name, user_elo, opp_elo, counts_for_metrics, left_theory_ply,"
    # 'none': chưa phân tích và không có việc nào đang chờ (ván đồng bộ cũ ngoài N ván gần nhất).
    " CASE WHEN analysis_status = 'pending' AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.kind = 'analyze'"
    " AND j.status IN ('queued', 'running') AND json_extract(j.payload, '$.game_id') = games.id)"
    " THEN 'none' ELSE analysis_status END AS analysis_status"
)


def _game_summary(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["counts_for_metrics"] = bool(d["counts_for_metrics"])
    return d


def list_games(
    conn: sqlite3.Connection, *, limit: int, offset: int, platform: str | None = None
) -> dict[str, Any]:
    where, params = "", []
    if platform:
        where, params = "WHERE platform = ?", [platform]
    total = conn.execute(f"SELECT COUNT(*) FROM games {where}", params).fetchone()[0]
    rows = conn.execute(
        f"SELECT {GAME_FIELDS} FROM games {where} ORDER BY played_at DESC, id DESC LIMIT ? OFFSET ?",
        [*params, limit, offset],
    ).fetchall()
    ids = [r["id"] for r in rows]
    counts: dict[int, dict[str, int]] = {i: {} for i in ids}
    if ids:
        marks = ",".join("?" * len(ids))
        for r in conn.execute(
            f"SELECT game_id, kind, COUNT(*) AS n FROM mistakes WHERE game_id IN ({marks})"
            " GROUP BY game_id, kind",
            ids,
        ):
            counts[r["game_id"]][r["kind"]] = r["n"]
    items = [{**_game_summary(r), "mistake_counts": counts[r["id"]]} for r in rows]
    return {"total": total, "items": items}


def _score(cp: int | None, mate: int | None, flip: bool) -> dict[str, int | None]:
    if flip:
        return {"cp": -cp if cp is not None else None, "mate": -mate if mate is not None else None}
    return {"cp": cp, "mate": mate}


def game_detail(conn: sqlite3.Connection, game_id: int) -> dict[str, Any] | None:
    row = conn.execute(f"SELECT {GAME_FIELDS}, pgn FROM games WHERE id = ?", (game_id,)).fetchone()
    if row is None:
        return None
    game = chess.pgn.read_game(io.StringIO(row["pgn"]))
    assert game is not None
    board = game.board()
    user_color = chess.WHITE if row["color"] == "white" else chess.BLACK
    start_fen = board.fen()

    moves: list[dict[str, Any]] = []
    boards_before: list[chess.Board] = []
    for ply, move in enumerate(game.mainline_moves(), start=1):
        boards_before.append(board.copy(stack=False))
        san = board.san(move)
        board.push(move)
        moves.append({"ply": ply, "uci": move.uci(), "san": san, "fen": board.fen()})

    analysis: list[dict[str, Any]] = []
    for a in conn.execute("SELECT * FROM move_analysis WHERE game_id = ? ORDER BY ply", (game_id,)):
        before = boards_before[a["ply"] - 1]
        mover_is_user = before.turn == user_color
        best = chess.Move.from_uci(a["best_uci"])
        analysis.append(
            {
                "ply": a["ply"],
                "is_user_move": bool(a["is_user_move"]),
                "phase": a["phase"],
                "class": a["class"],
                "missed_tactic": bool(a["missed_tactic"]),
                "wp_drop": a["wp_drop"],
                "best_uci": a["best_uci"],
                "best_san": before.san(best),
                # điểm sau nước đã đi, góc nhìn người dùng
                "eval_after": _score(a["cp_played"], a["mate_played"], flip=not mover_is_user),
                "eval_best": _score(a["cp_best"], a["mate_best"], flip=not mover_is_user),
                "top_lines": [
                    {**line, **_score(line["cp"], line["mate"], flip=not mover_is_user)}
                    for line in json.loads(a["top_lines"] or "[]")
                ],
                "clock_ms": a["clock_ms"],
                "engine_version": a["engine_version"],
                "depth": a["depth"],
            }
        )

    mistakes = [
        {
            "id": m["id"],
            "ply": m["ply"],
            "kind": m["kind"],
            "phase": m["phase"],
            "comment": json.loads(m["comment"]),
        }
        for m in conn.execute(
            "SELECT id, ply, kind, phase, comment FROM mistakes WHERE game_id = ? ORDER BY ply", (game_id,)
        )
    ]
    detail = _game_summary(row)
    detail.pop("pgn", None)
    return {
        **detail,
        "headers": dict(game.headers),
        "start_fen": start_fen,
        "moves": moves,
        "analysis": analysis,
        "mistakes": mistakes,
    }
