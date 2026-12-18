"""M5 tối thiểu: cây khai cuộc từ ``chess-openings`` (CC0).

- Nạp các file TSV (eco, name, pgn) vào ``opening_nodes``: thế cờ cuối mỗi dòng là nút có tên
  (``named = 1``); các thế cờ trung gian cũng được thêm (``named = 0``) để biết ván còn "trong
  lý thuyết" hay không.
- ``left_theory_ply`` = ply đầu tiên mà thế cờ sau nước đi không còn trong cây. Cùng một cách
  tính cho người dùng và cho bảng mức chuẩn (chỉ số ``theory_depth``).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import chess
import chess.pgn

from backend.core.config import APP_ROOT

log = logging.getLogger(__name__)

SOURCE = "chess-openings"
DEFAULT_DIR = APP_ROOT / "assets" / "chess-openings"
SETTINGS_KEY = "assets.chess_openings_sha1"


@dataclass(frozen=True)
class OpeningNode:
    epd: str
    eco: str
    name: str
    variation: str | None
    ply: int
    named: bool


@dataclass(frozen=True)
class OpeningTag:
    eco: str | None
    name: str | None
    named_ply: int | None  # ply của thế cờ có tên sâu nhất mà ván đi qua
    left_theory_ply: int | None  # None: ván không rời cây (hiếm)


def family_of(name: str) -> str:
    """Họ khai cuộc: phần tên trước dấu hai chấm ("Caro-Kann Defense: Advance" -> "Caro-Kann Defense")."""
    return name.partition(":")[0].strip()


def _split_name(full: str) -> str | None:
    _, sep, rest = full.partition(":")
    return rest.strip() if sep else None


def parse_tsv(text: str) -> list[OpeningNode]:
    """Đọc một file TSV; trả về các nút có tên và nút trung gian (chưa gộp trùng)."""
    nodes: list[OpeningNode] = []
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    for row in reader:
        eco, name, pgn = row["eco"].strip(), row["name"].strip(), row["pgn"].strip()
        # dạng "1. e4 e5 2. Nf3": bỏ số nước, còn lại là SAN (nhanh hơn bộ đọc PGN đầy đủ)
        sans = [tok for tok in pgn.split() if not tok[0].isdigit()]
        board = chess.Board()
        variation = _split_name(name)
        for i, san in enumerate(sans, start=1):
            try:
                board.push_san(san)
            except ValueError as exc:
                raise ValueError(f"Dòng khai cuộc lỗi: {eco} {name}: {san}") from exc
            nodes.append(OpeningNode(board.epd(), eco, name, variation, i, named=i == len(sans)))
    return nodes


def merge_nodes(nodes: Iterable[OpeningNode]) -> dict[str, OpeningNode]:
    """Gộp theo thế cờ: nút có tên thắng nút trung gian; cùng loại thì giữ dòng ngắn hơn
    (rồi tới mã ECO/tên nhỏ hơn) để kết quả ổn định."""
    best: dict[str, OpeningNode] = {}
    for n in nodes:
        cur = best.get(n.epd)
        if cur is None or (not n.named, n.ply, n.eco, n.name) < (not cur.named, cur.ply, cur.eco, cur.name):
            best[n.epd] = n
    return best


def _files_digest(files: Sequence[Path]) -> str:
    h = hashlib.sha1()
    for f in files:
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()


@lru_cache(maxsize=2)
def _parsed(digest: str, files: tuple[Path, ...]) -> dict[str, OpeningNode]:
    """Đọc và gộp các file TSV; cache theo SHA1 dữ liệu (đọc chậm vài giây)."""
    del digest  # chỉ dùng làm khóa cache
    return merge_nodes(n for f in files for n in parse_tsv(f.read_text(encoding="utf-8")))


def load_into_db(conn: sqlite3.Connection, directory: Path = DEFAULT_DIR, *, force: bool = False) -> int:
    """Nạp (hoặc nạp lại khi dữ liệu đổi) cây khai cuộc; trả về số nút đã ghi (0 nếu không cần)."""
    files = sorted(directory.glob("*.tsv"))
    if not files:
        raise FileNotFoundError(f"Không có file chess-openings trong {directory}")
    digest = _files_digest(files)
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (SETTINGS_KEY,)).fetchone()
    if not force and row is not None and json.loads(row["value"]) == digest:
        return 0
    merged = _parsed(digest, tuple(files))
    conn.execute("BEGIN")
    try:
        conn.execute("DELETE FROM opening_nodes WHERE source = ?", (SOURCE,))
        conn.executemany(
            "INSERT INTO opening_nodes (epd, eco, name, variation, source, ply, named)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(n.epd, n.eco, n.name, n.variation, SOURCE, n.ply, int(n.named)) for n in merged.values()],
        )
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (SETTINGS_KEY, json.dumps(digest)),
        )
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    log.info("openings_loaded", extra={"nodes": len(merged)})
    return len(merged)


class OpeningBook:
    """Tra cứu trong bộ nhớ (vài nghìn nút), nạp từ ``opening_nodes``."""

    def __init__(self, nodes: dict[str, OpeningNode]) -> None:
        self._nodes = nodes

    @classmethod
    def from_db(cls, conn: sqlite3.Connection) -> OpeningBook:
        rows = conn.execute("SELECT epd, eco, name, variation, ply, named FROM opening_nodes").fetchall()
        return cls(
            {
                r["epd"]: OpeningNode(
                    r["epd"], r["eco"], r["name"], r["variation"], r["ply"], bool(r["named"])
                )
                for r in rows
            }
        )

    @classmethod
    def from_files(cls, directory: Path = DEFAULT_DIR) -> OpeningBook:
        """Nạp thẳng từ file TSV, không cần DB (benchmark builder)."""
        files = sorted(directory.glob("*.tsv"))
        if not files:
            raise FileNotFoundError(f"Không có file chess-openings trong {directory}")
        return cls(_parsed(_files_digest(files), tuple(files)))

    def __len__(self) -> int:
        return len(self._nodes)

    def named_nodes(self) -> list[OpeningNode]:
        """Các thế cờ cuối của một dòng có tên trong chess-openings."""
        return [n for n in self._nodes.values() if n.named]

    def lookup(self, board: chess.Board) -> OpeningNode | None:
        return self._nodes.get(board.epd())

    def tag(self, moves: Sequence[chess.Move], start: chess.Board | None = None) -> OpeningTag:
        board = start.copy() if start else chess.Board()
        named: OpeningNode | None = None
        named_ply: int | None = None
        left: int | None = None
        for ply, move in enumerate(moves, start=1):
            board.push(move)
            node = self._nodes.get(board.epd())
            if node is None:
                left = ply
                break
            if node.named:
                named, named_ply = node, ply
        return OpeningTag(
            eco=named.eco if named else None,
            name=named.name if named else None,
            named_ply=named_ply,
            left_theory_ply=left,
        )


def tag_game(
    conn: sqlite3.Connection, book: OpeningBook, game_id: int, moves: Sequence[chess.Move]
) -> OpeningTag:
    """Ghi ECO, tên khai cuộc (theo chess-openings, thống nhất giữa các nền tảng) và
    ``left_theory_ply`` cho một ván. Không tìm được tên thì giữ giá trị nền tảng cung cấp."""
    tag = book.tag(moves)
    conn.execute(
        "UPDATE games SET eco = COALESCE(?, eco), opening_name = COALESCE(?, opening_name),"
        " left_theory_ply = ? WHERE id = ?",
        (tag.eco, tag.name, tag.left_theory_ply, game_id),
    )
    return tag
