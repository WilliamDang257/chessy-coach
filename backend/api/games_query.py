"""Đọc dữ liệu ván cho API (danh sách, chi tiết kèm phân tích từng nước và sai lầm).

Điểm trong response tính từ góc nhìn người dùng (docs/technical-design.md, Hợp đồng API).
"""

from __future__ import annotations

import io
import json
import re
import sqlite3
from collections.abc import Sequence
from typing import Any

import chess
import chess.pgn

from backend.engine.service import USER_PRIORITY
from backend.profile.bookmarks import get_bookmark
from backend.tactics.explain import Depth, explain_move

GAME_FIELDS = (
    "id, platform, platform_game_id, source, played_at, time_class, color, result, termination, eco,"
    " opening_name, white_name, black_name, user_elo, opp_elo, counts_for_metrics, left_theory_ply,"
    # 'none': chưa phân tích và không có việc nào đang chờ (ván đồng bộ cũ ngoài N ván gần nhất).
    " CASE WHEN analysis_status = 'pending' AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.kind = 'analyze'"
    " AND j.status IN ('queued', 'running') AND json_extract(j.payload, '$.game_id') = games.id)"
    " THEN 'none' ELSE analysis_status END AS analysis_status,"
    # Đang chờ với ưu tiên của người dùng (đã bấm “Ưu tiên” hoặc mở ván): chạy trước ván tự động.
    " EXISTS (SELECT 1 FROM jobs j WHERE j.kind = 'analyze' AND j.status = 'queued'"
    f" AND j.priority <= {USER_PRIORITY} AND json_extract(j.payload, '$.game_id') = games.id)"
    " AS analysis_prioritized"
)


def _game_summary(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["counts_for_metrics"] = bool(d["counts_for_metrics"])
    d["analysis_prioritized"] = bool(d["analysis_prioritized"])
    return d


def list_games(
    conn: sqlite3.Connection,
    *,
    limit: int,
    offset: int,
    platform: str | None = None,
    exclude_time_classes: Sequence[str] = (),
    bookmarked: bool = False,
    result: str | None = None,
    color: str | None = None,
    query: str = "",
) -> dict[str, Any]:
    """Danh sách ván, mới nhất trước.

    ``exclude_time_classes`` ẩn các thể thức đó (ván vẫn ở DB); ``bookmarked`` chỉ lấy ván đã đánh dấu.
    ``query`` tìm trong tên hai người chơi, tên khai cuộc và mã ECO. ``hidden`` là số ván bị ẩn chỉ vì bộ lọc
    thể thức; ``results`` đếm thắng/hòa/thua của mọi ván khớp bộ lọc, không chỉ trang đang xem.
    """
    base: list[str] = []
    params: list[Any] = []
    if platform:
        base.append("platform = ?")
        params.append(platform)
    if bookmarked:
        base.append("id IN (SELECT game_id FROM game_bookmarks)")
    if result:
        base.append("result = ?")
        params.append(result)
    if color:
        base.append("color = ?")
        params.append(color)
    if query.strip():
        like = "%" + re.sub(r"([\\%_])", r"\\\1", query.strip()) + "%"
        fields = ("white_name", "black_name", "opening_name", "eco")
        base.append("(" + " OR ".join(f"{f} LIKE ? ESCAPE '\\'" for f in fields) + ")")
        params.extend([like] * len(fields))
    base_params = list(params)
    conds = list(base)
    if exclude_time_classes:
        marks = ",".join("?" * len(exclude_time_classes))
        conds.append(f"time_class NOT IN ({marks})")
        params.extend(exclude_time_classes)
    where = f"WHERE {' AND '.join(conds)}" if conds else ""
    results = {"win": 0, "draw": 0, "loss": 0}
    for r in conn.execute(f"SELECT result, COUNT(*) AS n FROM games {where} GROUP BY result", params):
        results[r["result"]] = r["n"]
    total = sum(results.values())
    hidden = 0
    if exclude_time_classes:
        base_where = f"WHERE {' AND '.join(base)}" if base else ""
        hidden = conn.execute(f"SELECT COUNT(*) FROM games {base_where}", base_params).fetchone()[0] - total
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
    marks_by_game: dict[int, dict[str, Any]] = {}
    if ids:
        marks = ",".join("?" * len(ids))
        for r in conn.execute(
            f"SELECT game_id, note, created_at, updated_at FROM game_bookmarks WHERE game_id IN ({marks})",
            ids,
        ):
            marks_by_game[r["game_id"]] = {k: r[k] for k in ("note", "created_at", "updated_at")}
    items = [
        {**_game_summary(r), "mistake_counts": counts[r["id"]], "bookmark": marks_by_game.get(r["id"])}
        for r in rows
    ]
    return {"total": total, "hidden": hidden, "results": results, "items": items}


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
            "motif": m["motif"],
            "mindset": m["mindset"],
            "mindset_confidence": m["mindset_confidence"],
            "mindset_feedback": m["mindset_feedback"],
            "mindset_user_label": m["mindset_user_label"],
            "mindset_user_note": m["mindset_user_note"],
            "comment": json.loads(m["comment"]),
        }
        for m in conn.execute(
            "SELECT id, ply, kind, phase, motif, mindset, mindset_confidence, mindset_feedback,"
            " mindset_user_label,"
            " mindset_user_note, comment"
            " FROM mistakes WHERE game_id = ? ORDER BY ply",
            (game_id,),
        )
    ]
    detail = _game_summary(row)
    detail.pop("pgn", None)
    return {
        **detail,
        "bookmark": get_bookmark(conn, game_id),
        "headers": dict(game.headers),
        "start_fen": start_fen,
        "moves": moves,
        "analysis": analysis,
        "mistakes": mistakes,
    }


def game_explain(
    conn: sqlite3.Connection, game_id: int, ply: int, *, depth: Depth, mobility_delta: int
) -> dict[str, Any] | None:
    """``explain_move`` cho nước thứ ``ply`` của ván; dùng biến đã lưu khi phân tích (không gọi engine).

    Trả None nếu không có ván; ném ValueError nếu ``ply`` ngoài ván.
    """
    row = conn.execute("SELECT pgn, color FROM games WHERE id = ?", (game_id,)).fetchone()
    if row is None:
        return None
    game = chess.pgn.read_game(io.StringIO(row["pgn"]))
    assert game is not None
    board = game.board()
    moves = list(game.mainline_moves())
    if not 1 <= ply <= len(moves):
        raise ValueError(f"ply ngoài ván (1..{len(moves)})")
    for move in moves[: ply - 1]:
        board.push(move)
    analysis = conn.execute(
        "SELECT motifs, class, missed_tactic, wp_drop FROM move_analysis WHERE game_id = ? AND ply = ?",
        (game_id, ply),
    ).fetchone()
    annotation = json.loads(analysis["motifs"]) if analysis and analysis["motifs"] else None
    result = explain_move(
        board, moves[ply - 1], annotation=annotation, depth=depth, mobility_delta=mobility_delta
    )
    user_color = "white" if board.turn == chess.WHITE else "black"
    result.update(
        {
            "game_id": game_id,
            "ply": ply,
            "is_user_move": user_color == row["color"],
            "analyzed": analysis is not None,
            "class": analysis["class"] if analysis else None,
            "missed_tactic": bool(analysis["missed_tactic"]) if analysis else None,
            "wp_drop": analysis["wp_drop"] if analysis else None,
        }
    )
    return result
