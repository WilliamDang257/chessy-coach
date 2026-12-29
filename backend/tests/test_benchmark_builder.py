"""Benchmark builder: đọc kho Lichess theo luồng, lọc mẫu, phân tích (engine giả), dựng benchmarks.sqlite."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import chess
import chess.pgn

from backend.engine.stockfish import Line
from backend.goals.benchmark_status import PROGRESS_FILE, read_progress
from backend.goals.metrics import METRICS_VERSION, Score
from backend.tests.test_analysis import CFG
from tools.benchmark_builder.progress import ProgressWriter
from tools.benchmark_builder.publish import Publisher, publish
from tools.benchmark_builder.stream import accept, band_of, iter_games, text_chunks
from tools.benchmark_builder.work import analyse_samples, build, open_work, quotas, sample, source_label

# Ruy Lopez đóng, biến Breyer
MOVES = "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 d6 c3 O-O h3 Nb8 d4 Nbd7 c4 c6".split()  # noqa: SIM905


def lichess_game(site: str, white: int = 1510, black: int = 1550, tc: str = "600+0", **headers: str) -> str:
    game = chess.pgn.Game()
    game.headers.update(
        {"Event": "Rated Rapid game", "Site": site, "Result": "1-0", "WhiteElo": str(white),
         "BlackElo": str(black), "TimeControl": tc, "Termination": "Normal", **headers}
    )  # fmt: skip
    node: chess.pgn.GameNode = game
    for k, san in enumerate(MOVES):
        node = node.add_variation(node.board().parse_san(san))
        node.set_clock(600 - 5 * k)
    return str(game)


def test_iter_games_across_chunk_boundaries() -> None:
    text = "\n\n".join(lichess_game(f"https://lichess.org/g{k}") for k in range(3)) + "\n"
    chunks = (text[i : i + 37] for i in range(0, len(text), 37))
    games = list(iter_games(chunks))
    assert len(games) == 3
    assert all(g.startswith('[Event "Rated Rapid game"]') for g in games)
    assert '[Site "https://lichess.org/g2"]' in games[2]


def test_text_chunks_reads_zstd(tmp_path: Path) -> None:
    from compression.zstd import compress

    text = lichess_game("https://lichess.org/z") + "\n\n" + lichess_game("https://lichess.org/y")
    path = tmp_path / "lichess_db_standard_rated_2025-01.pgn.zst"
    # Nhiều frame nối tiếp như file của Lichess
    half = len(text) // 2
    path.write_bytes(compress(text[:half].encode()) + compress(text[half:].encode()))
    games = list(iter_games(text_chunks(str(path), "test")))
    assert len(games) == 2
    assert source_label(str(path)) == "lichess-db-2025-01"


def test_accept_filters() -> None:
    ok = accept(lichess_game("s"), CFG)
    assert ok is not None and ok.band == "1500-1600" and ok.time_class == "rapid"
    assert accept(lichess_game("s", black=1650), CFG) is None  # khác dải
    blitz = accept(lichess_game("s", tc="180+2"), CFG)
    assert blitz is not None and blitz.time_class == "blitz"
    assert accept(lichess_game("s", tc="60+0"), CFG) is None  # bullet
    assert accept(lichess_game("s", Event="Casual Rapid game"), CFG) is None
    assert accept(lichess_game("s", Termination="Abandoned"), CFG) is None
    assert accept(lichess_game("s", WhiteTitle="BOT"), CFG) is None
    assert accept(lichess_game("s", Variant="Chess960"), CFG) is None
    assert band_of(799, CFG) is None and band_of(2199, CFG) == "2100-2200" and band_of(2200, CFG) is None


class FakeEngine:
    """Đánh giá 0 cho mọi thế cờ; nước tốt nhất = nước hợp lệ đầu tiên."""

    version = "Stockfish 19"

    def __init__(self, _k: int) -> None:
        pass

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        pass

    async def analyse(self, board: chess.Board, *, depth: int, multipv: int, **_: Any) -> list[Line]:
        moves = list(board.legal_moves)[:multipv]
        return [Line(score=Score(cp=0), pv=(m,), depth=depth) for m in moves]


async def test_sample_analyse_build(tmp_path: Path) -> None:
    conn = open_work(tmp_path / "work.sqlite")
    games = [lichess_game(f"https://lichess.org/{k}") for k in range(3)]
    games.append(lichess_game("https://lichess.org/x", white=900, black=950))
    games.append(games[0])  # trùng: bỏ qua
    added = sample(conn, CFG, source="lichess_db_standard_rated_2025-01.pgn.zst", time_classes=["rapid"],
                   max_games=100, log=print, games=games)  # fmt: skip
    assert added == 4
    need = quotas(conn, CFG, ["rapid"])
    assert need[("1500-1600", "rapid")] == CFG.benchmark.games_per_band - 3
    blitz_need = quotas(conn, CFG, ["blitz"])
    blitz_min = CFG.benchmark.time_class_band_min["blitz"]
    assert min(int(band.split("-")[0]) for band, _ in blitz_need) == blitz_min
    assert sum(blitz_need.values()) == len(blitz_need) * CFG.benchmark.games_per_band

    # bản nhỏ: tối đa 1 ván mỗi dải; chạy lại không làm thêm; lọc thể loại không có ván nào
    writer = ProgressWriter(conn, None, 1, 2, targets=[tmp_path / "app" / PROGRESS_FILE])
    small = {"limit": None, "log": print, "engine_factory": FakeEngine, "per_band": 1,
             "on_progress": lambda d, t: writer.write("running", d, t)}  # fmt: skip
    assert await analyse_samples(conn, CFG, workers=2, threads=1, **small) == 2  # type: ignore[arg-type]
    snap = json.loads((tmp_path / "app" / PROGRESS_FILE).read_text(encoding="utf-8"))
    assert snap["state"] == "running" and snap["run"]["done"] == 2 and snap["run"]["total"] == 2
    assert snap["done"] == 2 and snap["target"] == 2  # 2 dải, mục tiêu 1 ván mỗi dải
    assert {(b["band"], b["done"], b["pending"], b["target"]) for b in snap["bands"]} == {
        ("1500-1600", 1, 2, 1), ("900-1000", 1, 0, 1)}  # fmt: skip
    status = read_progress(tmp_path / "app", CFG)
    assert status is not None and status["state"] == "running"
    later = datetime.now(UTC) + timedelta(minutes=CFG.benchmark.progress_stale_min + 1)
    stale = read_progress(tmp_path / "app", CFG, now=later)
    assert stale is not None and stale["state"] == "stalled" and stale["run"]["eta_s"] is None
    assert await analyse_samples(conn, CFG, workers=2, threads=1, **small) == 0  # type: ignore[arg-type]
    assert await analyse_samples(conn, CFG, workers=1, threads=1, limit=None, log=print,
                                 engine_factory=FakeEngine, time_classes=["classical"]) == 0  # fmt: skip
    done = await analyse_samples(
        conn, CFG, workers=2, threads=1, limit=None, log=print, engine_factory=FakeEngine
    )
    assert done == 2
    assert conn.execute("SELECT COUNT(*) FROM samples WHERE status = 'done'").fetchone()[0] == 4
    assert await analyse_samples(conn, CFG, workers=1, threads=1, limit=None, log=print,
                                 engine_factory=FakeEngine) == 0  # fmt: skip

    out = tmp_path / "benchmarks.sqlite"
    assert build(conn, CFG, out, log=print) > 0
    db = sqlite3.connect(out)
    row = db.execute(
        "SELECT median, n_games, engine_version, depth, metrics_version, source FROM benchmarks"
        " WHERE band = '1500-1600' AND time_class = 'rapid' AND metric = 'blunders_per_game'"
        " AND phase = 'all'"
    ).fetchone()
    assert row == (0.0, 3, "Stockfish 19", CFG.engine.metric_depth, METRICS_VERSION, "lichess-db-2025-01")
    theory = db.execute(
        "SELECT median FROM benchmarks WHERE band = '1500-1600' AND metric = 'theory_depth'"
    ).fetchone()[0]
    assert theory > 10  # Ruy Lopez đóng: nhiều nước trong cây khai cuộc
    db.close()

    # Xuất bảng cho app (thư mục dữ liệu); Publisher chỉ dựng lại sau mỗi publish_every ván
    app_dir = tmp_path / "appdata"
    assert publish(tmp_path / "work.sqlite", CFG, [app_dir], log=print) == 1
    assert (app_dir / "benchmarks.sqlite").is_file()
    pub = Publisher(tmp_path / "work.sqlite", CFG, [tmp_path / "pub"], every=3, log=print)
    pub.maybe(2)
    assert pub._thread is None
    pub.maybe(3)
    pub.final()
    assert (tmp_path / "pub" / "benchmarks.sqlite").is_file()


async def test_analyse_high_first(tmp_path: Path) -> None:
    conn = open_work(tmp_path / "work.sqlite")
    games = [lichess_game("https://lichess.org/lo", white=900, black=950),
             lichess_game("https://lichess.org/hi", white=2100, black=2150),
             lichess_game("https://lichess.org/mid", white=1510, black=1550)]  # fmt: skip
    sample(conn, CFG, source="x.pgn", time_classes=["rapid"], max_games=10, log=print, games=games)
    assert await analyse_samples(conn, CFG, workers=1, threads=1, limit=1, log=print,
                                 engine_factory=FakeEngine, high_first=True) == 1  # fmt: skip
    done = conn.execute("SELECT band FROM samples WHERE status = 'done'").fetchall()
    assert [r["band"] for r in done] == ["2100-2200"]


async def test_elo_range_samples_extra_and_goes_first(tmp_path: Path) -> None:
    conn = open_work(tmp_path / "work.sqlite")
    games = [lichess_game("https://lichess.org/far", white=900, black=950),
             lichess_game("https://lichess.org/near", white=1710, black=1750),
             lichess_game("https://lichess.org/in", white=1810, black=1850)]  # fmt: skip
    sample(conn, CFG, source="x.pgn", time_classes=["rapid"], max_games=10, log=print, games=games)
    need = quotas(conn, CFG, ["rapid"], per_band=400, elo=(1800, 2100))
    assert need == {("1800-1900", "rapid"): 399, ("1900-2000", "rapid"): 400, ("2000-2100", "rapid"): 400}
    order = []
    for _ in games:
        await analyse_samples(conn, CFG, workers=1, threads=1, limit=1, log=print,
                              engine_factory=FakeEngine, elo_first=(1800, 2100))  # fmt: skip
        order.append(conn.execute("SELECT group_concat(band) AS b FROM samples WHERE status='done'"
                                  " ORDER BY id").fetchone()["b"].count("-"))  # fmt: skip
        if len(order) == 1:
            assert conn.execute("SELECT band FROM samples WHERE status='done'").fetchone()[0] == "1800-1900"
        if len(order) == 2:
            assert conn.execute("SELECT band FROM samples WHERE status='pending'").fetchone()[0] == "900-1000"
    assert order == [1, 2, 3]


class HangingOnceEngine(FakeEngine):
    """Treo (TimeoutError) ở ván đầu tiên, sau đó chạy bình thường."""

    hung = False

    async def analyse(self, board: chess.Board, *, depth: int, multipv: int, **kw: Any) -> list[Line]:
        if not HangingOnceEngine.hung:
            HangingOnceEngine.hung = True
            raise TimeoutError
        return await super().analyse(board, depth=depth, multipv=multipv, **kw)


async def test_analyse_skips_hung_game(tmp_path: Path) -> None:
    conn = open_work(tmp_path / "work.sqlite")
    games = [lichess_game(f"https://lichess.org/h{k}") for k in range(2)]
    sample(conn, CFG, source="x.pgn", time_classes=["rapid"], max_games=10, log=print, games=games)
    assert await analyse_samples(conn, CFG, workers=1, threads=1, log=print,
                                 limit=None, engine_factory=HangingOnceEngine) == 1  # fmt: skip
    status = sorted(r["status"] for r in conn.execute("SELECT status FROM samples"))
    assert status == ["done", "failed"]
