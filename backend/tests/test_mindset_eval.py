"""Công cụ kiểm tra M6 trên ván thật: chọn nước sai, ghi báo cáo, bảng nhãn tay và chấm điểm."""

import csv
import json
from pathlib import Path

import chess

from backend.db.database import open_database, utcnow
from backend.engine.analysis import analyse_game, parse_pgn
from backend.engine.store import save_analysis
from backend.tests.test_analysis import CFG, SCHOLAR, scholar_fake_engine
from backend.tools.mindset_eval import (
    I18n,
    collect,
    needs_analysis,
    render_fact,
    score_report,
    score_sheet,
    write_report,
    write_sheet,
)

PGN = '[Link "https://www.chess.com/game/live/1"]\n[TimeControl "600"]\n\n' + SCHOLAR


async def analysed_db(tmp_path: Path):  # type: ignore[no-untyped-def]
    conn = open_database(tmp_path / "c.db")
    conn.execute(
        "INSERT INTO games (platform, source, pgn, played_at, time_class, color, result, eco, white_name,"
        " black_name, created_at)"
        " VALUES ('local', 'import', ?, '2026-12-01', 'rapid', 'black', 'loss', 'C20', 'opp', 'me', ?)",
        (PGN, utcnow()),
    )
    game_id = conn.execute("SELECT id FROM games").fetchone()[0]
    result = await analyse_game(
        parse_pgn(PGN), user_color=chess.BLACK, analyse=scholar_fake_engine(), engine_version="fake", cfg=CFG
    )
    save_analysis(conn, game_id, result)
    return conn, game_id


async def test_report_and_sheet(tmp_path: Path) -> None:
    conn, game_id = await analysed_db(tmp_path)
    assert not needs_analysis(conn, game_id, "done")
    m = conn.execute("SELECT mindset, mindset_confidence, mindset_matched FROM mistakes").fetchone()
    assert m["mindset"] == "no_threat_check"
    assert json.loads(m["mindset_matched"]) == {"no_threat_check": "high", "no_blunder_check": "high"}

    def no_log(_msg: str) -> None:
        pass

    # Không ván nào cần phân tích lại => không khởi động Stockfish.
    col = await collect(conn, CFG, blunders=20, sheet_size=50, max_games=10, log=no_log)
    assert col.games_analysed == 0 and len(col.blunders) == 1 and len(col.sheet) == 1

    tr = I18n("vi")
    report = tmp_path / "r.md"
    write_report(report, conn, CFG, tr, col)
    text = report.read_text(encoding="utf-8")
    assert "## 1. 3... Nf6" in text
    assert "https://www.chess.com/game/live/1" in text
    assert "Đối thủ trừng phạt bằng: Qxf7#" in text
    assert "Đe dọa trước nước đi" in text
    assert "Có thể bạn chưa hỏi “đối thủ muốn gì?”" in text and "`no_threat_check`" in text

    sheet = tmp_path / "s.csv"
    write_sheet(sheet, tr, col.sheet)
    rows = list(csv.DictReader(sheet.open(encoding="utf-8-sig", newline="")))
    assert rows[0]["move"] == "3... Nf6" and rows[0]["best"] == "g6"
    assert rows[0]["auto_label"] == "no_threat_check"
    assert "no_blunder_check (high)" in rows[0]["matched"]


async def test_old_analysis_needs_rerun(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "c.db")
    conn.execute(
        "INSERT INTO games (platform, source, pgn, played_at, time_class, color, result, created_at)"
        " VALUES ('local', 'import', ?, '2026-12-01', 'rapid', 'black', 'loss', ?)",
        (PGN, utcnow()),
    )
    conn.execute(
        "INSERT INTO move_analysis (game_id, ply, is_user_move, phase, epd_before, move_uci, best_uci,"
        " wp_best, wp_played, wp_drop, class, missed_tactic, motifs, engine_version, depth)"
        " VALUES (1, 6, 1, 'opening', 'x', 'g8f6', 'g7g6', 46, 0, 46, 'blunder', 0, ?, 'sf', 16)",
        (json.dumps({"best": None, "refutation": None}),),
    )
    assert needs_analysis(conn, 1, "done")  # bản cũ: thiếu khóa "threat"
    assert needs_analysis(conn, 1, "pending")

    # --analysed-only: bỏ qua ván cũ, không khởi động Stockfish
    col = await collect(conn, CFG, blunders=20, sheet_size=50, max_games=10, log=print, analysed_only=True)
    assert col.games_seen == 0 and col.games_analysed == 0 and col.blunders == []


def test_render_fact_matches_ui_templates() -> None:
    tr = I18n("vi")
    fact = {"type": "capture", "piece": "N", "from": "f3", "to": "e5", "captured": "p", "see": 1}
    assert render_fact(tr, fact, True) == "♘e5 ăn ♟e5, trao đổi có lợi khoảng 1 điểm quân."
    pos = {"type": "doubled_pawns_gained", "side": "opponent", "squares": ["c6", "c7"]}
    assert render_fact(tr, pos, True) == "Đối thủ có thêm tốt chồng: c6, c7."
    assert render_fact(tr, pos, False) == "Bạn có thêm tốt chồng: c6, c7."
    assert render_fact(tr, {"type": "unknown_fact"}, True) is None


def test_score_sheet(tmp_path: Path) -> None:
    sheet = tmp_path / "s.csv"
    rows = (
        [("greedy", "greedy")] * 6
        + [("let_go", "let_go")] * 3
        + [("let_go", "no_blunder_check")] * 3
        + [("rushed", "none")] * 5
        + [("", "no_cct"), ("no_cct", "")]
    )
    with sheet.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["mistake_id", "auto_label", "human_label"])
        w.writeheader()
        for i, (auto, human) in enumerate(rows):
            w.writerow({"mistake_id": i, "auto_label": auto, "human_label": human})
    scores, scored, missed = score_sheet(sheet)
    by = {s.rule: s for s in scores}
    assert scored == 18 and missed == 1  # dòng human trống bị bỏ qua
    assert by["greedy"].accuracy == 1.0 and by["greedy"].suggestion() is None
    assert by["let_go"].accuracy == 0.5 and by["let_go"].suggestion() == "medium_only"
    assert by["rushed"].accuracy == 0.0 and by["rushed"].suggestion() == "disabled"
    text = score_report(sheet)
    assert 'disabled = ["rushed"]' in text and 'medium_only = ["let_go"]' in text
