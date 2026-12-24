"""Ghép đánh giá thành dòng chấm điểm (không cần engine) và lưu vào DB."""

import json
from pathlib import Path

import chess
import pytest

from backend.core.config import load_config
from backend.db.database import open_database, utcnow
from backend.engine.analysis import (
    GameAnalysis,
    PositionEval,
    analyse_game,
    build_rows,
    mistake_comment,
    parse_pgn,
    score_to_text,
    terminal_score,
)
from backend.engine.stockfish import Line
from backend.engine.store import save_analysis
from backend.goals.metrics import Score

CFG = load_config()
SCHOLAR = "1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0"


def mv(uci: str) -> chess.Move:
    return chess.Move.from_uci(uci)


def line(uci: str, cp: int | None = None, mate: int | None = None) -> Line:
    return Line(score=Score(cp=cp, mate=mate), pv=(mv(uci),))


def scholar_evals() -> list[PositionEval | Score]:
    """Đánh giá giả, góc nhìn bên đi, cho từng thế cờ của Scholar's mate."""
    return [
        PositionEval(line("e2e4", 30), line("d2d4", 25)),  # trước 1.e4
        PositionEval(line("e7e5", -30), line("c7c5", -35)),  # trước 1...e5
        PositionEval(line("g1f3", 35), line("b1c3", 25)),  # trước 2.Bc4 (Bc4 không phải best)
        PositionEval(line("g8f6", -25), line("b8c6", -30)),  # trước 2...Nc6 (trùng second)
        PositionEval(line("g1f3", 30), line("d2d3", 20)),  # trước 3.Qh5
        PositionEval(line("g7g6", -40), line("d8e7", -60)),  # trước 3...Nf6?? (không trùng)
        PositionEval(line("h5f7", mate=1), line("c4f7", 100)),  # trước 4.Qxf7#
        Score(mate=0),  # Đen đã bị chiếu hết
    ]


def scholar_rows(user_color: chess.Color = chess.BLACK):  # type: ignore[no-untyped-def]
    parsed = parse_pgn(SCHOLAR)
    return build_rows(
        parsed.moves, scholar_evals(), user_color=user_color, clocks_ms=parsed.clocks_ms, cfg=CFG
    )


def test_rows_basic_fields() -> None:
    rows = scholar_rows()
    assert [r.ply for r in rows] == [1, 2, 3, 4, 5, 6, 7]
    assert [r.san for r in rows] == ["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6", "Qxf7#"]
    assert [r.is_user_move for r in rows] == [False, True, False, True, False, True, False]
    assert all(r.phase == "opening" for r in rows)
    assert rows[0].epd_before == chess.Board().epd()


def test_played_best_has_zero_drop() -> None:
    first = scholar_rows()[0]
    assert first.move_class == "best"
    assert first.wp_drop == 0.0
    assert first.score_played == first.score_best


def test_played_second_uses_second_score() -> None:
    nc6 = scholar_rows()[3]
    assert nc6.score_played == Score(cp=-30)
    assert nc6.move_class == "good"


def test_blunder_allowing_mate_uses_next_position() -> None:
    nf6 = scholar_rows()[5]
    assert nf6.score_played == Score(mate=-1)  # Trắng chiếu hết trong 1 => Đen bị chiếu hết
    assert nf6.wp_played == 0.0
    assert nf6.move_class == "blunder"
    assert nf6.mistake_kind == "blunder"


def test_mating_move_is_best_and_not_missed() -> None:
    mate = scholar_rows()[6]
    assert mate.move_class == "best"
    assert not mate.missed_tactic  # có đòn nhưng đã đi đúng
    assert mate.mistake_kind is None  # không phải nước của người dùng


def test_missed_tactic_flag_on_user_move() -> None:
    # Người dùng cầm Trắng: ở nước 4 đi Bxf7+ thay vì Qxf7# => bỏ lỡ đòn
    parsed = parse_pgn("1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Bxf7+ *")
    evals = [*scholar_evals()[:7], PositionEval(line("e8e7", -100), line("e8f8", -400))]
    rows = build_rows(parsed.moves, evals, user_color=chess.WHITE, clocks_ms=parsed.clocks_ms, cfg=CFG)
    last = rows[-1]
    assert last.missed_tactic
    assert last.mistake_kind in {"blunder", "mistake", "inaccuracy", "missed_tactic"}


def test_eval_count_must_match() -> None:
    parsed = parse_pgn(SCHOLAR)
    with pytest.raises(ValueError):
        build_rows(parsed.moves, scholar_evals()[:-1], user_color=chess.WHITE, clocks_ms=[], cfg=CFG)


def test_terminal_scores() -> None:
    mated = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3")
    assert terminal_score(mated) == Score(mate=0)
    stalemate = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert terminal_score(stalemate) == Score(cp=0)
    assert terminal_score(chess.Board()) is None


def test_score_text() -> None:
    assert score_to_text(Score(cp=120)) == "+1.2"
    assert score_to_text(Score(cp=-40)) == "-0.4"
    assert score_to_text(Score(mate=3)) == "#3"


def test_clock_parsing() -> None:
    pgn = '[TimeControl "600+0"]\n\n1. e4 { [%clk 0:10:00] } e5 { [%clk 0:09:58.5] } *'
    assert parse_pgn(pgn).clocks_ms == [600_000, 598_500]


def test_invalid_pgn_rejected() -> None:
    with pytest.raises(ValueError):
        parse_pgn("1. e4 e5 2. Qxf7 *")


def test_comment_template() -> None:
    c = mistake_comment(scholar_rows()[5])
    assert c["template"] == "comment.blunder"
    assert c["params"]["played"] == "Nf6"
    assert c["params"]["best"] == "g6"


def scholar_fake_engine(calls: list[tuple[str, int]] | None = None):  # type: ignore[no-untyped-def]
    """Engine giả cho Scholar's mate: tra đánh giá theo EPD; thế bỏ lượt trước 3...Nf6 đe dọa Qxf7#."""
    evals = scholar_evals()
    parsed = parse_pgn(SCHOLAR)
    epd_to_eval = {}
    b = chess.Board()
    for k, m in enumerate(parsed.moves):
        epd_to_eval[b.epd()] = evals[k]
        b.push(m)
    null_epd = "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq -"

    async def fake(board: chess.Board, depth: int, multipv: int) -> list[Line]:
        if calls is not None:
            calls.append((board.epd(), depth))
        if board.epd() == null_epd:
            return [line("h5f7", mate=1)]
        ev = epd_to_eval[board.epd()]
        assert isinstance(ev, PositionEval)
        return [ev.best] + ([ev.second] if ev.second else [])

    return fake


async def test_display_pass_uses_its_own_analyse() -> None:
    """Lượt phụ (biến hiển thị + thế bỏ lượt) đi qua ``analyse_display`` để có giới hạn thời gian riêng."""
    parsed = parse_pgn(SCHOLAR)
    metric_calls: list[tuple[str, int]] = []
    display_calls: list[tuple[str, int]] = []
    await analyse_game(
        parsed,
        user_color=chess.BLACK,
        analyse=scholar_fake_engine(metric_calls),
        analyse_display=scholar_fake_engine(display_calls),
        engine_version="fake",
        cfg=CFG,
    )
    assert len(metric_calls) == 7 and {d for _, d in metric_calls} == {CFG.engine.metric_depth}
    # Nf6: biến hiển thị ở display_depth + thế bỏ lượt (đe dọa) ở metric_depth
    assert sorted(d for _, d in display_calls) == sorted([CFG.engine.display_depth, CFG.engine.metric_depth])


async def test_analyse_game_with_fake_engine() -> None:
    parsed = parse_pgn(SCHOLAR)
    calls: list[tuple[str, int]] = []
    fake = scholar_fake_engine(calls)
    steps: list[tuple[str, int, int]] = []
    result = await analyse_game(
        parsed,
        user_color=chess.BLACK,
        analyse=fake,
        engine_version="fake",
        cfg=CFG,
        on_progress=lambda stage, done, total: steps.append((stage, done, total)),
    )
    assert steps[0] == ("positions", 0, 8) and ("positions", 8, 8) in steps
    assert steps[-2:] == [("mistakes", 0, 1), ("mistakes", 1, 1)]
    assert result.final_score == Score(mate=0)
    metric_calls = [c for c in calls if c[1] == CFG.engine.metric_depth]
    display_calls = [c for c in calls if c[1] == CFG.engine.display_depth]
    # 7 thế cờ (thế cuối là chiếu hết, không gọi engine) + 1 thế bỏ lượt để tìm đe dọa trước Nf6
    assert len(metric_calls) == 8
    assert len(display_calls) == 1  # chỉ nước sai của người dùng (Nf6)
    nf6 = result.rows[5]
    assert nf6.top_lines is not None
    assert nf6.top_lines[0]["pv_san"] == ["g6"]
    assert nf6.motifs is not None
    assert nf6.motifs["threat"]["pv_san"] == ["Qxf7#"]
    assert nf6.motifs["threat"]["wp_loss"] > 40  # wp trước nước ~46%, bỏ lượt => bị chiếu hết
    assert nf6.mindset is not None
    assert nf6.mindset.label == "no_threat_check"
    assert "no_blunder_check" in nf6.mindset.matched
    assert nf6.mindset.confidence == "medium"  # nhiều nhãn cùng khớp


def test_save_analysis_roundtrip(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "c.db")
    conn.execute(
        "INSERT INTO games (platform, source, pgn, played_at, time_class, color, result, eco, created_at)"
        " VALUES ('local', 'import', ?, '2026-01-01', 'rapid', 'black', 'loss', 'C20', ?)",
        (SCHOLAR, utcnow()),
    )
    game_id = conn.execute("SELECT id FROM games").fetchone()[0]
    analysis = GameAnalysis(rows=scholar_rows(), engine_version="Stockfish 19", depth=16)
    save_analysis(conn, game_id, analysis)
    save_analysis(conn, game_id, analysis)  # chạy lại không lỗi khóa trùng

    assert conn.execute("SELECT COUNT(*) FROM move_analysis").fetchone()[0] == 7
    mistakes = conn.execute("SELECT ply, kind, eco, comment FROM mistakes").fetchall()
    assert [(m["ply"], m["kind"], m["eco"]) for m in mistakes] == [(6, "blunder", "C20")]
    assert json.loads(mistakes[0]["comment"])["params"]["best"] == "g6"
    assert conn.execute("SELECT analysis_status FROM games").fetchone()[0] == "done"
