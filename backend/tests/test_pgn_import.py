from pathlib import Path

import chess
import pytest

from backend.core.config import load_config
from backend.core.events import EventBus
from backend.core.jobs import JobQueue, JobWorker
from backend.db.database import open_database
from backend.engine.service import AnalysisService
from backend.engine.stockfish import Line
from backend.goals.metrics import Score
from backend.sync.pgn_import import detect_platform_id, parse_pgn_file
from backend.sync.service import import_pgn

CFG = load_config()

LICHESS_GAME = """[Event "Rated Rapid game"]
[Site "https://lichess.org/AbCd1234"]
[Date "2026.12.01"]
[UTCDate "2026.12.01"]
[UTCTime "10:00:00"]
[White "willy"]
[Black "opponent"]
[Result "0-1"]
[WhiteElo "1500"]
[BlackElo "1520"]
[TimeControl "600+0"]
[ECO "C20"]
[Opening "King's Pawn Game"]
[Termination "Normal"]

1. e4 { [%clk 0:10:00] } e5 { [%clk 0:10:00] } 2. Nf3 { [%clk 0:09:55] } Nc6 { [%clk 0:09:50] }
3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O 9. h3 Nb8 10. d4 Nbd7 0-1
"""
LICHESS_PLIES = 20

LOCAL_GAME = """[Event "Casual"]
[Date "2026.11.30"]
[White "Bot"]
[Black "willy"]
[Result "1-0"]
[TimeControl "900+10"]

1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0
"""


@pytest.mark.parametrize(
    ("site", "expected"),
    [
        ("https://www.chess.com/game/live/123456789", ("chesscom", "123456789")),
        ("https://www.chess.com/game/daily/987", ("chesscom", "987")),
        ("https://www.chess.com/game/555", ("chesscom", "555")),
        ("https://lichess.org/AbCd1234", ("lichess", "AbCd1234")),
        ("https://lichess.org/AbCd1234WxYz", ("lichess", "AbCd1234")),  # link theo màu quân
        ("https://lichess.org/AbCd1234/black#12", ("lichess", "AbCd1234")),
        ("Chess.com", ("local", None)),
        ("?", ("local", None)),
    ],
)
def test_detect_platform_id(site: str, expected: tuple[str, str | None]) -> None:
    headers = chess.pgn.Headers(Site=site)
    assert detect_platform_id(headers) == expected


def test_parse_multi_game_file() -> None:
    ok, errors = parse_pgn_file(LICHESS_GAME + "\n" + LOCAL_GAME, usernames=["Willy"], color=None, cfg=CFG)
    assert errors == []
    lichess, local = (p.record for p in ok)
    assert (lichess.platform, lichess.platform_game_id, lichess.color, lichess.result) == (
        "lichess",
        "AbCd1234",
        "white",
        "loss",
    )
    assert lichess.time_class == "rapid"
    assert lichess.played_at == "2026-12-01T10:00:00Z"
    assert (lichess.user_elo, lichess.opp_elo) == (1500, 1520)
    assert lichess.counts_for_metrics  # rapid, đủ 10 nước
    assert (local.platform, local.color, local.result, local.termination) == (
        "local",
        "black",
        "loss",
        "checkmate",
    )
    assert local.fingerprint and lichess.fingerprint is None
    assert not local.counts_for_metrics  # dưới 10 nước


def test_color_unknown_and_override() -> None:
    ok, errors = parse_pgn_file(LOCAL_GAME, usernames=[], color=None, cfg=CFG)
    assert ok == [] and errors[0][1].code == "user_color_unknown"
    ok, errors = parse_pgn_file(LOCAL_GAME, usernames=[], color="white", cfg=CFG)
    assert ok[0].record.result == "win"


def test_empty_and_invalid() -> None:
    assert parse_pgn_file("", usernames=[], color="white", cfg=CFG)[1][0][1].code == "pgn_empty"
    _, errors = parse_pgn_file(
        '[Result "1-0"]\n\n1. e4 e5 2. Ke3 Qxe3 1-0', usernames=[], color="white", cfg=CFG
    )
    assert errors[0][1].code == "pgn_invalid"


class FakeEngine:
    """Engine giả: luôn coi nước hợp lệ đầu tiên là tốt nhất, điểm 0."""

    version = "fake-1"

    async def analyse(
        self,
        board: chess.Board,
        *,
        depth: int,
        multipv: int,
        game_key: object = None,
        time_limit: float | None = None,
    ) -> list[Line]:
        moves = list(board.legal_moves)[:multipv]
        return [Line(score=Score(cp=0 - 10 * i), pv=(m,)) for i, m in enumerate(moves)]


async def test_import_then_analyze_end_to_end(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "c.db")
    bus = EventBus()
    queue = JobQueue(conn)
    handlers: dict = {}
    AnalysisService(conn, FakeEngine(), queue, bus, CFG).register(handlers)

    summary = await import_pgn(
        conn, bus, LICHESS_GAME + "\n" + LOCAL_GAME, usernames=["willy"], color=None, cfg=CFG
    )
    assert len(summary.added) == 2 and summary.duplicates == [] and summary.errors == []

    again = await import_pgn(conn, bus, LOCAL_GAME, usernames=["willy"], color=None, cfg=CFG)
    assert again.added == [] and again.duplicates == [summary.added[1]]

    worker = JobWorker(queue, handlers)
    while await worker.run_once():
        pass
    statuses = [r[0] for r in conn.execute("SELECT analysis_status FROM games ORDER BY id")]
    assert statuses == ["done", "done"]
    n_moves = conn.execute(
        "SELECT COUNT(*) FROM move_analysis WHERE game_id = ?", (summary.added[0],)
    ).fetchone()[0]
    assert n_moves == LICHESS_PLIES
    engine_versions = {r[0] for r in conn.execute("SELECT DISTINCT engine_version FROM move_analysis")}
    assert engine_versions == {"fake-1"}
    assert conn.execute("SELECT COUNT(*) FROM jobs WHERE status = 'done'").fetchone()[0] == 2
