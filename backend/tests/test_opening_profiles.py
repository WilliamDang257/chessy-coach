"""Hồ sơ khai cuộc (tools/benchmark_builder/profiles.py) và tải tiếp khi mất kết nối."""

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import chess
import chess.pgn
import httpx
import pytest

from backend.core import download
from backend.engine.stockfish import Line
from backend.goals.metrics import Score
from backend.openings.book import OpeningBook
from backend.tests.test_analysis import CFG
from tools.benchmark_builder.profiles import (
    build_profiles,
    collect,
    evaluate_mainlines,
    family_of,
    mainline_epd,
    profile_game,
    san_tokens,
    theory_branches,
)
from tools.benchmark_builder.work import open_work

RUY = "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 d6 c3 O-O h3 Nb8 d4 Nbd7 c4 c6 Nc3 Bb7 Bg5 h6"
CARO = "e4 c6 d4 d5 e5 Bf5 Nf3 e6 Be2 c5 Be3 Nd7 O-O Ne7 c3 Nc6 Nbd2 Be7 a3 O-O b4 a6 Nb3 Qb6 Qd2 Rfc8"

PCFG = CFG.model_copy(update={"benchmark": CFG.benchmark.model_copy(update={"profile_min_games": 2})})


def game_text(sans: str, site: str, result: str = "1-0", white: int = 1510, black: int = 1550) -> str:
    game = chess.pgn.Game()
    game.headers.update(
        {"Event": "Rated Rapid game", "Site": site, "Result": result, "WhiteElo": str(white),
         "BlackElo": str(black), "TimeControl": "600+0", "Termination": "Normal"}
    )  # fmt: skip
    node: chess.pgn.GameNode = game
    for k, san in enumerate(sans.split()):
        node = node.add_variation(node.board().parse_san(san))
        node.set_clock(600 - 5 * k)
    return str(game)


@pytest.fixture(scope="module")
def book() -> OpeningBook:
    return OpeningBook.from_files()


def test_san_tokens_skip_comments_and_numbers() -> None:
    assert san_tokens("1. e4 { [%clk 0:10:00] } 1... e5?! 2. Nf3 $1 (2. f4) 1-0") == ["e4", "e5", "Nf3"]


def test_profile_game_features(book: OpeningBook) -> None:
    pg = profile_game(game_text(RUY, "r1"), PCFG, book, ("rapid",))
    assert pg is not None
    assert pg.family == "Ruy Lopez" and pg.eco.startswith("C")
    assert pg.band == "1500-1600" and pg.result == 1.0 and pg.plies == 26
    assert pg.castling == "both_kingside"
    # sau nước 12
    assert pg.structure == "a2 b2 c4 d4 e4 f2 g2 h3/a6 b5 c6 d6 e5 f7 g7 h7"
    assert "w:d4" in pg.breaks and "w:c4" in pg.breaks  # d4 chạm e5, c4 chạm b5
    assert len(pg.prefix.split()) == PCFG.benchmark.profile_theory_plies
    caro = profile_game(game_text(CARO, "c1", "0-1"), PCFG, book, ("rapid",))
    assert caro is not None and caro.family == "Caro-Kann Defense"
    assert "b:c5" in caro.breaks  # ...c5 phá trung tâm d4
    # lọc
    assert profile_game(game_text(RUY, "x", white=1500, black=1900), PCFG, book, ("rapid",)) is None
    assert profile_game(game_text(RUY, "x"), PCFG, book, ("classical",)) is None
    assert family_of("Caro-Kann Defense: Advance Variation") == "Caro-Kann Defense"


def test_theory_branches_counts_popular_splits() -> None:
    prefixes = ["e2e4 e7e5"] * 10 + ["e2e4 c7c5"] * 10 + ["d2d4 d7d5"] * 1
    share = PCFG.benchmark.model_copy(update={"profile_branch_share": 0.1})
    cfg = PCFG.model_copy(update={"benchmark": share})
    # Trắng: e4 (20) và d4 (1 < 10%): không rẽ nhánh. Đen sau e4: e5 và c5 đều >= 10%: 2 nhánh.
    assert theory_branches(prefixes, cfg) == (0, 2)


class FakeEngine:
    version = "Stockfish test"

    async def analyse(self, board: chess.Board, *, depth: int, multipv: int, **_: Any) -> list[Line]:
        return [Line(score=Score(cp=30 if board.turn == chess.WHITE else -30), pv=(), depth=depth)]


async def test_collect_and_build_profiles(tmp_path: Path, book: OpeningBook) -> None:
    conn = open_work(tmp_path / "work.sqlite")
    games = [game_text(RUY, f"r{k}", "1-0" if k % 2 else "1/2-1/2") for k in range(4)]
    games += [game_text(CARO, f"c{k}", "0-1", white=1810, black=1850) for k in range(3)]
    games.append(game_text(RUY, "r0"))  # trùng
    capped = PCFG.benchmark.model_copy(update={"profile_games_per_family_band": 3})
    cfg = PCFG.model_copy(update={"benchmark": capped})
    added = collect(
        conn, cfg, source="x", time_classes=["rapid"], max_games=100, log=print, games=games, book=book
    )
    assert added == 6  # Ruy Lopez chạm trần 3 ván mỗi dải
    assert await evaluate_mainlines(conn, cfg, FakeEngine(), log=print, book=book) == 2
    assert await evaluate_mainlines(conn, cfg, FakeEngine(), log=print, book=book) == 0  # đã chấm

    db = sqlite3.connect(tmp_path / "b.sqlite")
    db.row_factory = sqlite3.Row
    assert build_profiles(conn, cfg, db, log=print) == 4  # mỗi họ: 'all' + một dải
    ruy = db.execute("SELECT * FROM opening_profiles WHERE family = 'Ruy Lopez' AND band = 'all'").fetchone()
    assert ruy["games"] == 3 and ruy["mainline_eval_cp"] == 30
    assert ruy["white_win"] + ruy["draw"] + ruy["black_win"] == pytest.approx(1)
    assert json.loads(ruy["castling"])["both_kingside"] == 1
    structs = json.loads(ruy["structures"])
    assert structs[0]["share"] == 1 and structs[0]["white"].startswith("a2")
    breaks = json.loads(ruy["pawn_breaks"])
    assert {"move": "d4", "share": 1.0} in breaks["white"]
    assert ruy["avg_length"] == 13 and ruy["early_finish"] == 1
    assert ruy["endgame_rate"] == 0
    caro = db.execute(
        "SELECT * FROM opening_profiles WHERE family = 'Caro-Kann Defense' AND band = '1800-1900'"
    )
    assert caro.fetchone()["black_win"] == 1
    assert (
        mainline_epd(book, "Caro-Kann Defense")
        == chess.Board("rnbqkbnr/pp1ppppp/2p5/8/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2").epd()
    )


def test_http_download_resumes_after_reset(monkeypatch: pytest.MonkeyPatch) -> None:
    data = b"0123456789abcdefghij"
    monkeypatch.setattr(download, "CHUNK", 4)
    calls: list[str | None] = []

    class Broken(httpx.SyncByteStream):
        def __iter__(self) -> Iterator[bytes]:
            yield data[:8]
            raise httpx.ReadError("reset")

    def handler(request: httpx.Request) -> httpx.Response:
        rng = request.headers.get("Range")
        calls.append(rng)
        if rng is None:
            return httpx.Response(200, stream=Broken())
        start = int(rng.removeprefix("bytes=").rstrip("-"))
        return httpx.Response(206, content=data[start:])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    seen: list[tuple[int, int | None]] = []
    got = b"".join(
        download.http_chunks(
            "https://x/y.pgn.zst",
            "test",
            client=client,
            backoff_s=0,
            on_progress=lambda r, t: seen.append((r, t)),
        )
    )
    assert got == data and seen[-1][0] == len(data)
    assert calls == [None, "bytes=8-"]
