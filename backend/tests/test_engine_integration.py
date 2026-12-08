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
        "[engine]\nmetric_depth = 8\ndisplay_depth = 10\nrequest_timeout_s = 20\n", encoding="utf-8"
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
