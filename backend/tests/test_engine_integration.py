"""Tích hợp Stockfish thật ở độ sâu thấp. Bỏ qua nếu chưa chạy ``python -m tools.fetch_assets``."""

from pathlib import Path

import chess
import pytest

from backend.core.config import load_config
from backend.engine.analysis import analyse_game, parse_pgn
from backend.engine.stockfish import StockfishProcess

pytestmark = pytest.mark.engine


@pytest.fixture
def cfg(tmp_path: Path):  # type: ignore[no-untyped-def]
    override = tmp_path / "c.toml"
    override.write_text(
        "[engine]\nmetric_depth = 8\ndisplay_depth = 10\n"
        "request_timeout_s = 20\nmax_time_per_position_s = 10\n",
        encoding="utf-8",
    )
    c = load_config(override)
    if not c.engine.resolved_path().is_file():
        pytest.skip("Chưa có Stockfish: chạy python -m tools.fetch_assets")
    return c


@pytest.fixture
async def engine(cfg):  # type: ignore[no-untyped-def]
    sf = StockfishProcess(cfg.engine.resolved_path(), threads=1, hash_mb=16, timeout_s=20, name="test")
    await sf.start()
    yield sf
    await sf.stop()


async def test_engine_finds_mate_in_one(engine) -> None:  # type: ignore[no-untyped-def]
    board = chess.Board("r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4")
    lines = await engine.analyse(board, depth=6, multipv=2)
    assert lines[0].move == chess.Move.from_uci("h5f7")
    assert lines[0].score.mate == 1
    assert len(lines) == 2
    assert engine.version.startswith("Stockfish")


async def test_analyse_scholars_mate(engine, cfg) -> None:  # type: ignore[no-untyped-def]
    parsed = parse_pgn("1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0")

    async def analyse(board: chess.Board, depth: int, multipv: int):  # type: ignore[no-untyped-def]
        return await engine.analyse(board, depth=depth, multipv=multipv, game_key="g1")

    result = await analyse_game(
        parsed, user_color=chess.BLACK, analyse=analyse, engine_version=engine.version, cfg=cfg
    )
    nf6 = result.rows[5]
    assert nf6.san == "Nf6"
    assert nf6.move_class == "blunder"
    assert nf6.best_san != "Nf6"
    assert nf6.top_lines and len(nf6.top_lines) == cfg.engine.display_multipv
    assert result.rows[6].move_class == "best"
    # Biến phạt của Nf6 là Qxf7#: motif chính của blunder là mate, lưu kèm cả biến tốt nhất
    assert nf6.motifs is not None and nf6.motifs["refutation"]["pv_san"][0] == "Qxf7#"
    assert nf6.motif == "mate"
    assert nf6.motifs["best"]["pv_san"][0] == nf6.best_san


async def test_live_stream_updates_and_stops(engine) -> None:  # type: ignore[no-untyped-def]
    from backend.engine.live import LiveAnalyzer

    live = LiveAnalyzer(engine.protocol, max_updates_per_sec=20)
    board = chess.Board()
    updates = []
    async for update in live.stream(board, multipv=3):
        updates.append(update)
        if len(updates) >= 3 and update.depth >= 8:
            break  # bên gọi dừng lặp => phân tích được dừng
    assert len(updates[-1].lines) == 3
    assert [line.rank for line in updates[-1].lines] == [1, 2, 3]
    assert all(line.pv_san for line in updates[-1].lines)
    depths = [u.depth for u in updates]
    assert depths == sorted(depths)
    # engine vẫn dùng được sau khi dừng
    lines = await engine.analyse(board, depth=4, multipv=1)
    assert lines


async def test_time_limit_stops_at_reached_depth(engine) -> None:  # type: ignore[no-untyped-def]
    """Máy chậm: hết thời gian thì trả kết quả ở độ sâu đã đạt, không treo tới watchdog."""
    import time

    board = chess.Board("r1bq1rk1/pp2bppp/2n1pn2/2pp4/3P4/2PBPN2/PP1N1PPP/R2QK2R w KQ - 0 8")
    start = time.monotonic()
    lines = await engine.analyse(board, depth=60, multipv=2, time_limit=0.5)
    assert time.monotonic() - start < 5
    assert lines and lines[0].depth is not None and 1 <= lines[0].depth < 60


async def test_analysis_records_lowest_depth_reached(cfg) -> None:  # type: ignore[no-untyped-def]
    from backend.engine.stockfish import Line
    from backend.goals.metrics import Score

    parsed = parse_pgn("1. e4 e5 2. Nf3 Nc6 1/2-1/2")

    async def shallow(board: chess.Board, depth: int, multipv: int):  # type: ignore[no-untyped-def]
        moves = list(board.legal_moves)[:multipv]
        reached = 5 if board.fullmove_number == 2 else depth
        return [Line(score=Score(cp=0, mate=None), pv=(m,), depth=reached) for m in moves]

    result = await analyse_game(parsed, user_color=chess.WHITE, analyse=shallow, engine_version="x", cfg=cfg)
    assert result.depth == 5
