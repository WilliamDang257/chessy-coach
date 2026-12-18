"""Lưu kết quả phân tích ván vào ``move_analysis`` và ``mistakes`` (một transaction)."""

from __future__ import annotations

import json
import sqlite3

from backend.engine.analysis import GameAnalysis, comment_json


def save_analysis(conn: sqlite3.Connection, game_id: int, analysis: GameAnalysis) -> None:
    """Ghi đè kết quả cũ của ván (ví dụ khi đổi bản Stockfish) và đánh dấu ``analysis_status``."""
    eco_row = conn.execute("SELECT eco FROM games WHERE id = ?", (game_id,)).fetchone()
    if eco_row is None:
        raise LookupError(f"game_not_found: {game_id}")
    eco = eco_row["eco"]
    conn.execute("BEGIN")
    try:
        conn.execute("DELETE FROM move_analysis WHERE game_id = ?", (game_id,))
        conn.execute("DELETE FROM mistakes WHERE game_id = ?", (game_id,))
        conn.execute("DELETE FROM game_digests WHERE game_id = ?", (game_id,))
        for r in analysis.rows:
            conn.execute(
                """
                INSERT INTO move_analysis (
                  game_id, ply, is_user_move, phase, epd_before, move_uci, best_uci,
                  cp_best, mate_best, cp_second, mate_second, cp_played, mate_played,
                  wp_best, wp_second, wp_played, wp_drop, class, missed_tactic,
                  motifs, top_lines, clock_ms, engine_version, depth
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    game_id,
                    r.ply,
                    int(r.is_user_move),
                    r.phase,
                    r.epd_before,
                    r.move.uci(),
                    r.best.uci(),
                    r.score_best.cp,
                    r.score_best.mate,
                    r.score_second.cp if r.score_second else None,
                    r.score_second.mate if r.score_second else None,
                    r.score_played.cp,
                    r.score_played.mate,
                    round(r.wp_best, 2),
                    round(r.wp_second, 2) if r.wp_second is not None else None,
                    round(r.wp_played, 2),
                    round(r.wp_drop, 2),
                    r.move_class,
                    int(r.missed_tactic),
                    json.dumps(r.motifs) if r.motifs is not None else None,
                    json.dumps(r.top_lines) if r.top_lines is not None else None,
                    r.clock_ms,
                    analysis.engine_version,
                    analysis.depth,
                ),
            )
            kind = r.mistake_kind
            if kind is not None:
                ms = r.mindset
                conn.execute(
                    "INSERT INTO mistakes (game_id, ply, phase, eco, motif, kind, mindset,"
                    " mindset_confidence, mindset_matched, comment) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        game_id,
                        r.ply,
                        r.phase,
                        eco,
                        r.motif,
                        kind,
                        ms.label if ms else None,
                        ms.confidence if ms else None,
                        json.dumps(ms.matched) if ms else None,
                        comment_json(r),
                    ),
                )
        conn.execute("UPDATE games SET analysis_status = 'done' WHERE id = ?", (game_id,))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
