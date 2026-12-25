"""Hàm xử lý của các công cụ phiên, phân tích, kiến thức và cá nhân (giai đoạn 4).

Tham số đã được registry kiểm tra theo model trong ``catalog.py``; ở đây chỉ kiểm tra ràng buộc dữ liệu
(nước có trong ván, nhãn tư duy hợp lệ...) và trả lỗi có mã để Claude tự sửa.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from typing import TYPE_CHECKING, Any

import chess

from backend.coach.rules import rules_version
from backend.core.errors import AppError
from backend.core.secrets_store import LICHESS_TOKEN
from backend.db.database import utcnow
from backend.goals import service as goals_service
from backend.goals.metrics import Score, classify_move, win_probability
from backend.openings.book import family_of
from backend.openings.explorer import explorer_stats
from backend.openings.repertoire import node_at
from backend.profile import move_notes
from backend.profile.cards import card_for_ply
from backend.profile.prefs import coach_prefs as prefs_of
from backend.puzzles.store import PuzzleFilter, select_puzzles, store_state
from backend.tactics.features import direct_facts
from backend.tactics.mindset import LABELS
from backend.tactics.motifs import detect_motifs as find_motifs
from backend.tools.engine_lines import analyse_position, line_json
from backend.tools.game_facts import load_game, move_number, parse_fen, parse_move
from backend.tools.registry import current_caller

if TYPE_CHECKING:
    from backend.context import AppContext
    from backend.core.config import AppConfig
    from backend.tools.catalog import (
        DetectMotifs,
        GameRef,
        GetEngineLines,
        GetPuzzles,
        LookupKnowledge,
        PlayerProfile,
        SaveSessionNote,
    )

SCORE = {"win": 1.0, "draw": 0.5, "loss": 0.0}


# --- phiên ----------------------------------------------------------------------------------------------


async def save_session_note(ctx: AppContext, p: SaveSessionNote) -> dict[str, Any]:
    game = load_game(ctx.conn, p.game_id)
    n = len(game.moves)
    bad = [ply for ply in p.review_plies + [u.ply for u in p.mindset_updates] if not 1 <= ply <= n]
    if bad:
        raise AppError("invalid_ply", f"ply ngoài ván (1..{n})", details={"plies": bad})
    for u in p.mindset_updates:
        if u.verdict == "relabel" and u.label not in LABELS:
            raise AppError("invalid_label", "relabel cần label hợp lệ", details={"labels": list(LABELS)})
        if not ctx.conn.execute(
            "SELECT 1 FROM mistakes WHERE game_id = ? AND ply = ?", (p.game_id, u.ply)
        ).fetchone():
            raise AppError(
                "mistake_not_found", f"Nước {u.ply} không phải sai lầm đã ghi nhận", details={"ply": u.ply}
            )
    conn = ctx.conn
    conn.execute("BEGIN")
    try:
        cur = conn.execute(
            "INSERT INTO session_notes (game_id, created_at, summary, lessons, review_plies, asked_questions,"
            " mindset_updates, source) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                p.game_id,
                utcnow(),
                p.summary,
                json.dumps(p.lessons, ensure_ascii=False),
                json.dumps(sorted(set(p.review_plies))),
                json.dumps(p.asked_questions),
                json.dumps([u.model_dump() for u in p.mindset_updates], ensure_ascii=False),
                "chat" if current_caller.get() == "chat" else "claude",
            ),
        )
        for u in p.mindset_updates:
            conn.execute(
                "UPDATE mistakes SET mindset_feedback = ?, mindset_user_label = ?, mindset_user_note = ?"
                " WHERE game_id = ? AND ply = ?",
                (u.verdict, u.label if u.verdict == "relabel" else None, u.note, p.game_id, u.ply),
            )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    cards = {ply: card_for_ply(conn, p.game_id, ply, "claude") for ply in sorted(set(p.review_plies))}
    return {
        "note_id": cur.lastrowid,
        "review_plies": sorted(set(p.review_plies)),
        "mindset_updates": len(p.mindset_updates),
        "cards_created": [ply for ply, card in cards.items() if card is not None],
        "cards_skipped": [
            ply for ply, card in cards.items() if card is None
        ],  # nước của đối thủ/chưa phân tích
    }


# --- phân tích ------------------------------------------------------------------------------------------


async def get_engine_lines(ctx: AppContext, p: GetEngineLines) -> dict[str, Any]:
    cfg = ctx.cfg
    max_plies = cfg.tools.line_max_plies
    out: dict[str, Any]
    stored: list[dict[str, Any]] = []
    if p.game_id is not None:
        assert p.ply is not None
        game = load_game(ctx.conn, p.game_id)
        board = game.board_before(p.ply)
        user_pov = board.turn == game.user_color
        out = {"game_id": p.game_id, "ply": p.ply, "fen": board.fen(), "pov": "user"}
        row = ctx.conn.execute(
            "SELECT top_lines FROM move_analysis WHERE game_id = ? AND ply = ?", (p.game_id, p.ply)
        ).fetchone()
        stored = json.loads(row["top_lines"] or "[]") if row else []
    else:
        assert p.fen is not None
        board = parse_fen(p.fen)
        user_pov = True
        out = {"fen": board.fen(), "pov": "side_to_move"}
    if board.is_game_over():
        raise AppError("game_over", "Thế cờ đã kết thúc", details={"result": board.result()})

    def pov(wp: float) -> float:
        return round(wp if user_pov else 100 - wp, 1)

    if len(stored) >= p.n:  # dùng biến đã lưu khi phân tích ván (độ sâu hiển thị), không chạy engine
        lines = []
        for k, item in enumerate(stored[: p.n], start=1):
            score = Score(cp=item["cp"], mate=item["mate"])
            moves = [chess.Move.from_uci(u) for u in item["pv_uci"]]
            j = line_json(board, moves, score, ctx, max_plies=max_plies)
            lines.append({"rank": k, **j, "wp": pov(j["wp"])})
        out["source"] = {"stored": True, "depth": cfg.engine.display_depth}
        scores = [Score(cp=ln["cp"], mate=ln["mate"]) for ln in stored]
        pvs = [chess.Move.from_uci(ln["pv_uci"][0]) for ln in stored if ln["pv_uci"]]
    else:
        result = await analyse_position(ctx, board, p.n)
        lines = []
        for k, line in enumerate(result, start=1):
            j = line_json(board, line.pv, line.score, ctx, max_plies=max_plies)
            lines.append({"rank": k, **j, "wp": pov(j["wp"])})
        out["source"] = {
            "engine": ctx.engine_bg.version,
            "depth": result[0].depth if result else None,
            "time_limit_s": cfg.tools.engine_time_s,
        }
        scores = [line.score for line in result]
        pvs = [line.pv[0] for line in result if line.pv]
    out["lines"] = lines
    if p.move is not None and scores:
        move = parse_move(board, p.move)
        wp_best = win_probability(scores[0], cfg.winprob)
        if move in pvs:
            played = scores[pvs.index(move)]
        else:
            after = board.copy(stack=False)
            after.push(move)
            if after.is_game_over():
                played = Score(mate=1) if after.is_checkmate() else Score(cp=0)
            else:
                played = (await analyse_position(ctx, after, 1))[0].score.flipped()
        wp_played = win_probability(played, cfg.winprob)
        cls = classify_move(
            played_is_best=bool(pvs) and move == pvs[0],
            wp_best=wp_best,
            wp_played=wp_played,
            cfg=cfg.classification,
        )
        out["move"] = {
            "san": board.san(move),
            "uci": move.uci(),
            "cp": played.cp,
            "mate": played.mate,
            "wp": pov(wp_played),
            "wp_drop": round(max(0.0, wp_best - wp_played), 1),
            "class": cls,
        }
    return out


async def detect_motifs(ctx: AppContext, p: DetectMotifs) -> dict[str, Any]:
    board = parse_fen(p.fen)
    b = board.copy(stack=False)
    moves: list[chess.Move] = []
    for text in p.line:
        move = parse_move(b, text)
        moves.append(move)
        b.push(move)
    line = line_json(board, moves, Score(cp=0), ctx, max_plies=len(moves))
    return {
        "line_san": line["san"],
        "motifs": find_motifs(board, moves, max_plies=len(moves)),
        "first_move": direct_facts(board, moves[0]),
        "final_fen": b.fen(),
    }


# --- kiến thức ------------------------------------------------------------------------------------------


async def lookup_knowledge(ctx: AppContext, p: LookupKnowledge) -> dict[str, Any]:
    if p.fen is None and any(part in ("opening", "stats", "tablebase") for part in p.parts):
        raise AppError("fen_required", "Các phần opening, stats, tablebase cần fen")
    out: dict[str, Any] = {}
    board = parse_fen(p.fen) if p.fen else None
    for part in dict.fromkeys(p.parts):
        if part == "opening":
            assert board is not None
            node = ctx.book.lookup(board)
            out["opening"] = (
                {"eco": node.eco, "name": node.name, "in_book": True}
                if node
                else {"in_book": False, "hint": "Position is outside the opening tree (theory has ended)."}
            )
            mine = node_at(ctx.conn, board.epd())
            out["opening"]["in_repertoire"] = mine is not None
            if mine is not None:
                keys = ("move_san", "times", "share", "score", "engine_ok", "best_san")
                out["opening"]["repertoire"] = {k: mine[k] for k in keys}
        elif part == "stats":
            assert board is not None
            try:
                out["stats"] = await explorer_stats(
                    ctx.conn,
                    ctx.http,
                    ctx.cfg,
                    token=ctx.secrets.get(LICHESS_TOKEN),
                    fen=board.fen(),
                    elo_band=p.elo_band,
                )
            except AppError as exc:
                out["stats"] = {"error": {"code": exc.code, "message": exc.message}}
        else:  # books (M7), tablebase (M10): giai đoạn 6
            out[part] = {
                "error": {"code": "not_implemented", "message": f"{part} is not available in this version"}
            }
    return out


# --- cá nhân --------------------------------------------------------------------------------------------


def _ratings(conn: sqlite3.Connection, platform: str | None) -> list[dict[str, Any]]:
    sql = "SELECT platform, time_class, date, rating FROM rating_history"
    params: list[Any] = []
    if platform:
        sql += " WHERE platform = ?"
        params.append(platform)
    groups: dict[tuple[str, str], list[Any]] = defaultdict(list)
    for r in conn.execute(sql + " ORDER BY date", params):
        groups[(r["platform"], r["time_class"])].append(r)
    out = []
    for (plat, tc), rows in groups.items():
        monthly: dict[str, int] = {}
        for r in rows:
            monthly[r["date"][:7]] = r["rating"]  # rating cuối tháng
        out.append(
            {
                "platform": plat,
                "time_class": tc,
                "current": rows[-1]["rating"],
                "peak": max(r["rating"] for r in rows),
                "last_months": [[m, v] for m, v in list(monthly.items())[-6:]],
            }
        )
    return out


def coach_prefs(ctx: AppContext) -> dict[str, Any]:
    return prefs_of(ctx.conn, ctx.cfg)


def _opening_scores(
    conn: sqlite3.Connection, platform: str | None, min_games: int = 3
) -> list[dict[str, Any]]:
    sql = (
        "SELECT opening_name, color, result FROM games"
        " WHERE opening_name IS NOT NULL AND counts_for_metrics = 1"
    )
    params: list[Any] = []
    if platform:
        sql += " AND platform = ?"
        params.append(platform)
    groups: dict[tuple[str, str], list[float]] = defaultdict(list)
    for r in conn.execute(sql, params):
        groups[(family_of(r["opening_name"]), r["color"])].append(SCORE[r["result"]])
    rows = sorted(
        (
            (round(sum(v) / len(v), 2), -len(v), fam, color)
            for (fam, color), v in groups.items()
            if len(v) >= min_games
        )
    )[:5]
    return [{"opening": fam, "color": color, "games": -n, "score": score} for score, n, fam, color in rows]


def _player_profile(
    conn: sqlite3.Connection, cfg: AppConfig, engine_version: str | None, p: PlayerProfile
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "coach_prefs": prefs_of(conn, cfg),
        "rules_version": rules_version(),
        "ratings": _ratings(conn, p.platform),
        "worst_openings": _opening_scores(conn, p.platform),
    }
    goals = goals_service.active_goals(conn, cfg)
    if goals:
        g = goals[0]
        gap = goals_service.goal_gap(conn, cfg, g["goal_id"], engine_version=engine_version)
        out["goal"] = {
            k: g[k] for k in ("goal_id", "target_elo", "platform", "time_class", "deadline", "current_elo")
        }
        out["weaknesses"] = gap["top_weaknesses"]
        if gap.get("insufficient_data"):
            out["insufficient_data"] = gap["insufficient_data"]
    motifs = conn.execute(
        "SELECT motif, COUNT(*) AS n FROM mistakes WHERE motif IS NOT NULL"
        " GROUP BY motif ORDER BY n DESC LIMIT 5"
    ).fetchall()
    out["frequent_mistake_motifs"] = [{"motif": r["motif"], "count": r["n"]} for r in motifs]
    notes = move_notes.summary(conn, cfg, platform=p.platform or "all", size=cfg.profile.default_games)
    if notes["count"]:
        out["move_notes"] = {k: notes[k] for k in ("count", "style", "insights", "recent")}
    return out


async def get_player_profile(ctx: AppContext, p: PlayerProfile) -> dict[str, Any]:
    version = ctx.engine_bg.version
    return await ctx.db.read(lambda conn: _player_profile(conn, ctx.cfg, version, p))


def _compare_with_past(conn: sqlite3.Connection, p: GameRef) -> dict[str, Any]:
    game = load_game(conn, p.game_id)
    row = game.row
    out: dict[str, Any] = {"game_id": p.game_id}
    if row["opening_name"]:
        family = family_of(row["opening_name"])
        same = [
            r
            for r in conn.execute(
                "SELECT id, played_at, result, opening_name FROM games WHERE id != ? AND color = ?"
                " AND opening_name IS NOT NULL ORDER BY played_at DESC",
                (p.game_id, row["color"]),
            )
            if family_of(r["opening_name"]) == family
        ]
        scores = [SCORE[r["result"]] for r in same]
        out["same_opening"] = {
            "opening": family,
            "color": row["color"],
            "games": len(same),
            "score": round(sum(scores) / len(scores), 2) if scores else None,
            "recent": [
                {"game_id": r["id"], "played_at": r["played_at"][:10], "result": r["result"]}
                for r in same[:3]
            ],
        }
    repeats = []
    for m in conn.execute(
        "SELECT DISTINCT motif FROM mistakes WHERE game_id = ? AND motif IS NOT NULL", (p.game_id,)
    ):
        earlier = conn.execute(
            "SELECT m.game_id, m.ply, g.played_at FROM mistakes m JOIN games g ON g.id = m.game_id"
            " WHERE m.motif = ? AND m.game_id != ? ORDER BY g.played_at DESC",
            (m["motif"], p.game_id),
        ).fetchall()
        if earlier:
            repeats.append(
                {
                    "motif": m["motif"],
                    "times_before": len(earlier),
                    "examples": [
                        {"game_id": e["game_id"], "ply": e["ply"], "number": move_number(e["ply"])}
                        for e in earlier[:3]
                    ],
                }
            )
    out["repeated_motifs"] = sorted(repeats, key=lambda r: -r["times_before"])
    return out


async def compare_with_past(ctx: AppContext, p: GameRef) -> dict[str, Any]:
    return await ctx.db.read(lambda conn: _compare_with_past(conn, p))


# --- puzzle ---------------------------------------------------------------------------------------------


async def get_puzzles(ctx: AppContext, p: GetPuzzles) -> dict[str, Any]:
    if not (store_state(ctx.conn) or {}).get("count"):
        raise AppError("puzzles_not_imported", "Kho puzzle chưa được nạp: mở trang Puzzle trong app để nạp")
    f = PuzzleFilter(themes=tuple(p.themes), rating_min=p.rating_min, rating_max=p.rating_max, count=p.count)
    found = await ctx.db.read(lambda conn: select_puzzles(conn, ctx.cfg.puzzles, f))
    keys = ("id", "start_fen", "to_move", "opponent_move", "solution_san", "rating", "themes")
    return {
        "rating_range": found["rating_range"],
        "rating_group": found["rating_group"],
        "puzzles": [{k: pz[k] for k in keys} for pz in found["puzzles"]],
    }
