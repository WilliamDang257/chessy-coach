from pathlib import Path

import chess
import pytest

from backend.db.database import open_database, utcnow
from backend.engine.analysis import parse_pgn
from backend.openings.book import OpeningBook, load_into_db, merge_nodes, parse_tsv, tag_game

SAMPLE = (
    "eco\tname\tpgn\n"
    "C20\tKing's Pawn Game\t1. e4 e5\n"
    "C60\tRuy Lopez\t1. e4 e5 2. Nf3 Nc6 3. Bb5\n"
    "C44\tKing's Pawn Game: Tayler Opening\t1. e4 e5 2. Nf3 Nc6 3. Be2\n"
    "B00\tKing's Pawn Game\t1. e4\n"
)


def moves(san_line: str) -> list[chess.Move]:
    return parse_pgn(san_line + " *").moves


def test_parse_tsv_named_and_intermediate_nodes() -> None:
    nodes = parse_tsv(SAMPLE)
    ruy = [n for n in nodes if n.name == "Ruy Lopez"]
    assert [n.ply for n in ruy] == [1, 2, 3, 4, 5]
    assert [n.named for n in ruy] == [False, False, False, False, True]
    tayler = next(n for n in nodes if n.named and n.eco == "C44")
    assert tayler.variation == "Tayler Opening"


def test_merge_prefers_named_then_shorter() -> None:
    merged = merge_nodes(parse_tsv(SAMPLE))
    after_e4 = merged[_epd("1. e4")]
    assert (after_e4.eco, after_e4.named) == ("B00", True)  # nút có tên thắng nút trung gian của C20/C60
    after_nf3 = merged[_epd("1. e4 e5 2. Nf3")]
    assert not after_nf3.named and after_nf3.eco in {"C60", "C44"}


def _epd(line: str) -> str:
    b = chess.Board()
    for m in moves(line):
        b.push(m)
    return b.epd()


def test_tag_named_and_left_theory() -> None:
    book = OpeningBook(merge_nodes(parse_tsv(SAMPLE)))
    tag = book.tag(moves("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6"))
    assert (tag.eco, tag.name, tag.named_ply, tag.left_theory_ply) == ("C60", "Ruy Lopez", 5, 6)
    # đi qua thế trung gian rồi rời cây: tên là nút có tên sâu nhất đã đi qua
    tag = book.tag(moves("1. e4 e5 2. Nf3 d6"))
    assert (tag.eco, tag.left_theory_ply) == ("C20", 4)
    tag = book.tag(moves("1. a4"))
    assert (tag.eco, tag.name, tag.left_theory_ply) == (None, None, 1)
    assert book.tag(moves("1. e4")).left_theory_ply is None  # chưa rời cây


def test_load_real_assets_once(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "c.db")
    n = load_into_db(conn)
    assert n > 3000
    assert load_into_db(conn) == 0  # dữ liệu không đổi thì không nạp lại
    book = OpeningBook.from_db(conn)
    assert len(book) == n
    tag = book.tag(moves("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7"))
    assert tag.eco == "C84" and tag.name is not None and tag.name.startswith("Ruy Lopez")
    named = conn.execute("SELECT COUNT(*) FROM opening_nodes WHERE named = 1").fetchone()[0]
    assert 3000 < named < n


def test_load_missing_dir(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "c.db")
    with pytest.raises(FileNotFoundError):
        load_into_db(conn, tmp_path / "none")


def test_tag_game_updates_row_and_keeps_platform_name_when_unknown(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "c.db")
    for eco, name in (("X00", "Platform name"), (None, None)):
        conn.execute(
            "INSERT INTO games (platform, source, pgn, played_at, time_class, color, result, eco,"
            " opening_name, created_at)"
            " VALUES ('local', 'import', '*', '2026', 'rapid', 'white', 'win', ?, ?, ?)",
            (eco, name, utcnow()),
        )
    book = OpeningBook(merge_nodes(parse_tsv(SAMPLE)))
    tag_game(conn, book, 1, moves("1. a4 e5"))
    tag_game(conn, book, 2, moves("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6"))
    rows = [
        tuple(r) for r in conn.execute("SELECT eco, opening_name, left_theory_ply FROM games ORDER BY id")
    ]
    assert rows == [("X00", "Platform name", 1), ("C60", "Ruy Lopez", 6)]
