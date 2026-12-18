"""Hồ sơ khai cuộc: thống kê ý tưởng cho từng họ khai cuộc từ kho ván Lichess.

Không dùng engine cho từng ván (chỉ python-chess), nên đọc được nhiều ván hơn mẫu mức chuẩn:
``collect`` lưu đặc trưng gọn của từng ván vào file làm việc, ``evaluate_mainlines`` chấm thế cuối
biến chính của mỗi họ bằng Stockfish, ``build_profiles`` gom thành bảng ``opening_profiles``.
Cách tính từng cột: docs/technical-design.md, mục "Dựng bảng mức chuẩn".
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from typing import Any

import chess

from backend.core.config import AppConfig
from backend.goals.metrics import PhaseTracker, time_class_from_control
from backend.openings.book import OpeningBook
from tools.benchmark_builder.stream import band_of, headers_of, iter_games, text_chunks

Log = Callable[[str], None]

PROFILE_SCHEMA = """
CREATE TABLE IF NOT EXISTS profile_games (
  site       TEXT PRIMARY KEY,
  family     TEXT NOT NULL,
  eco        TEXT NOT NULL,
  band       TEXT NOT NULL,
  time_class TEXT NOT NULL,
  result     REAL NOT NULL,             -- điểm của Trắng: 1 / 0.5 / 0
  plies      INTEGER NOT NULL,
  endgame    INTEGER NOT NULL,          -- ván có vào tàn cuộc không (cùng ngưỡng [phase])
  castling   TEXT NOT NULL,
  structure  TEXT,                      -- vị trí tốt hai bên ở ply profile_structure_ply
  breaks     TEXT NOT NULL,             -- JSON ["w:f4", "b:c5"]
  prefix     TEXT NOT NULL              -- các nước UCI đầu ván (profile_theory_plies)
);
CREATE INDEX IF NOT EXISTS idx_profile_family ON profile_games(family, band);
CREATE TABLE IF NOT EXISTS profile_evals (
  family         TEXT PRIMARY KEY,
  epd            TEXT NOT NULL,
  cp             INTEGER,               -- góc nhìn Trắng; NULL nếu engine báo chiếu hết
  depth          INTEGER NOT NULL,
  engine_version TEXT NOT NULL
);
"""

PROFILE_TABLE = """
CREATE TABLE opening_profiles (
  family        TEXT NOT NULL,
  eco_range     TEXT NOT NULL,
  band          TEXT NOT NULL,
  games         INTEGER NOT NULL,
  white_win REAL, draw REAL, black_win REAL,
  structures    TEXT,
  castling      TEXT,
  pawn_breaks   TEXT,
  avg_length    REAL, early_finish REAL, endgame_rate REAL,
  theory_branches_white INTEGER, theory_branches_black INTEGER,
  mainline_eval_cp INTEGER,
  PRIMARY KEY (family, band)
);
"""

CASTLING_KINDS = ("both_kingside", "both_queenside", "opposite", "one_side", "none")
_COMMENT = re.compile(r"\{[^}]*\}|\([^)]*\)|\$\d+")
_RESULTS = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}


def family_of(name: str) -> str:
    """Họ khai cuộc = phần tên trước dấu hai chấm ("Caro-Kann Defense: Advance" -> "Caro-Kann Defense")."""
    return name.partition(":")[0].strip()


def san_tokens(movetext: str) -> list[str]:
    """Các nước SAN trong phần nước đi của PGN (bỏ chú thích, số nước, kết quả)."""
    out = []
    for tok in _COMMENT.sub(" ", movetext).split():
        if tok[0].isdigit() and ("." in tok or tok in _RESULTS or tok == "1/2-1/2"):
            continue
        if tok == "*":
            continue
        out.append(tok.rstrip("!?"))
    return out


def _castle_kind(white: str | None, black: str | None) -> str:
    if white and black:
        if white == black:
            return f"both_{white}"
        return "opposite"
    return "one_side" if white or black else "none"


def _pawn_structure(board: chess.Board) -> str:
    def squares(color: chess.Color) -> str:
        pawns = sorted(board.pieces(chess.PAWN, color), key=lambda s: (chess.square_file(s), s))
        return " ".join(chess.square_name(s) for s in pawns)

    return f"{squares(chess.WHITE)}/{squares(chess.BLACK)}"


def _is_break(board: chess.Board, move: chess.Move) -> bool:
    """Nước tốt không ăn quân mà sau đó tấn công một tốt đối phương (ví dụ ...c5 vào d4, f4 vào e5)."""
    if board.piece_type_at(move.from_square) != chess.PAWN or board.is_capture(move):
        return False
    color = board.turn
    attacked = chess.BB_PAWN_ATTACKS[color][move.to_square]
    return bool(attacked & board.pieces_mask(chess.PAWN, not color))


@dataclass(frozen=True)
class ProfileGame:
    site: str
    family: str
    eco: str
    band: str
    time_class: str
    result: float
    plies: int
    endgame: bool
    castling: str
    structure: str | None
    breaks: tuple[str, ...]
    prefix: str


def profile_game(
    game_text: str, cfg: AppConfig, book: OpeningBook, time_classes: Collection[str]
) -> ProfileGame | None:
    """Đặc trưng một ván cho hồ sơ khai cuộc, hoặc ``None`` nếu ván không dùng được."""
    h = headers_of(game_text)
    if not h.get("Event", "").startswith("Rated") or h.get("Variant", "Standard") != "Standard":
        return None
    if h.get("Termination") not in {"Normal", "Time forfeit"} or "BOT" in (
        h.get("WhiteTitle"),
        h.get("BlackTitle"),
    ):
        return None
    result = _RESULTS.get(h.get("Result", ""))
    time_class = time_class_from_control(h.get("TimeControl"), cfg.time_class)
    if result is None or time_class is None or time_class not in time_classes:
        return None
    try:
        white, black = int(h["WhiteElo"]), int(h["BlackElo"])
    except KeyError, ValueError:
        return None
    b = cfg.benchmark
    if (
        abs(white - black) > b.profile_max_elo_diff
        or band_of(white, cfg) is None
        or band_of(black, cfg) is None
    ):
        return None
    band = band_of((white + black) // 2, cfg)
    if band is None:
        return None
    movetext = game_text.split("\n\n", 1)[1] if "\n\n" in game_text else ""
    board = chess.Board()
    phases = PhaseTracker(cfg.phases)
    moves: list[chess.Move] = []
    castled: dict[chess.Color, str | None] = {chess.WHITE: None, chess.BLACK: None}
    breaks: list[str] = []
    structure: str | None = None
    endgame = False
    try:
        for san in san_tokens(movetext):
            move = board.parse_san(san)
            if phases.phase_for(board) == "endgame":
                endgame = True
            if board.is_castling(move) and castled[board.turn] is None:
                castled[board.turn] = "kingside" if board.is_kingside_castling(move) else "queenside"
            if len(moves) < b.profile_break_plies and _is_break(board, move):
                label = f"{'w' if board.turn == chess.WHITE else 'b'}:{chess.square_name(move.to_square)}"
                if label not in breaks:
                    breaks.append(label)
            board.push(move)
            moves.append(move)
            if len(moves) == b.profile_structure_ply:
                structure = _pawn_structure(board)
    except ValueError:
        return None
    if not moves:
        return None
    if not endgame and phases.phase_for(board) == "endgame":
        endgame = True
    tag = book.tag(moves)
    if tag.name is None or tag.eco is None:
        return None
    return ProfileGame(
        site=h.get("Site", ""),
        family=family_of(tag.name),
        eco=tag.eco,
        band=band,
        time_class=time_class,
        result=result,
        plies=len(moves),
        endgame=endgame,
        castling=_castle_kind(castled[chess.WHITE], castled[chess.BLACK]),
        structure=structure,
        breaks=tuple(breaks),
        prefix=" ".join(m.uci() for m in moves[: b.profile_theory_plies]),
    )


def collect(
    conn: sqlite3.Connection,
    cfg: AppConfig,
    *,
    source: str,
    time_classes: Iterable[str],
    max_games: int,
    log: Log,
    games: Iterable[str] | None = None,
    book: OpeningBook | None = None,
) -> int:
    """Đọc kho ván, lưu đặc trưng tới ``profile_games_per_family_band`` ván mỗi (họ, dải); trả số ván mới."""
    conn.executescript(PROFILE_SCHEMA)
    book = book or OpeningBook.from_files()
    classes = tuple(time_classes)
    cap = cfg.benchmark.profile_games_per_family_band
    have: Counter[tuple[str, str]] = Counter(
        {
            (r[0], r[1]): r[2]
            for r in conn.execute("SELECT family, band, COUNT(*) FROM profile_games GROUP BY 1, 2")
        }
    )
    stream = games if games is not None else iter_games(text_chunks(source, cfg.sync.user_agent))
    seen = added = 0
    started = time.monotonic()
    for text in stream:
        seen += 1
        if seen % 200_000 == 0:
            log(
                f"Đã xem {seen:,} ván, lưu {added:,} ({len(have)} nhóm họ × dải,"
                f" {time.monotonic() - started:.0f} s)"
            )
        if seen > max_games:
            break
        pg = profile_game(text, cfg, book, classes)
        if pg is None or have[(pg.family, pg.band)] >= cap:
            continue
        cur = conn.execute(
            "INSERT OR IGNORE INTO profile_games VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                pg.site,
                pg.family,
                pg.eco,
                pg.band,
                pg.time_class,
                pg.result,
                pg.plies,
                int(pg.endgame),
                pg.castling,
                pg.structure,
                json.dumps(pg.breaks),
                pg.prefix,
            ),
        )
        if cur.rowcount:
            have[(pg.family, pg.band)] += 1
            added += 1
    log(f"Xong: đã xem {seen:,} ván, lưu thêm {added:,} ván cho hồ sơ khai cuộc")
    return added


def top_families(conn: sqlite3.Connection, cfg: AppConfig) -> list[str]:
    rows = conn.execute(
        "SELECT family, COUNT(*) AS n FROM profile_games GROUP BY family HAVING n >= ?"
        " ORDER BY n DESC, family LIMIT ?",
        (cfg.benchmark.profile_min_games, cfg.benchmark.profile_families),
    ).fetchall()
    return [r[0] for r in rows]


def mainline_epd(book: OpeningBook, family: str) -> str | None:
    """Thế cuối biến chính: nút mang đúng tên họ (dòng ngắn nhất); không có thì dòng ngắn nhất của họ."""
    exact = [n for n in book.named_nodes() if n.name == family]
    nodes = exact or [n for n in book.named_nodes() if family_of(n.name) == family]
    if not nodes:
        return None
    return min(nodes, key=lambda n: (n.ply, n.eco, n.name)).epd


async def evaluate_mainlines(
    conn: sqlite3.Connection, cfg: AppConfig, engine: Any, *, log: Log, book: OpeningBook | None = None
) -> int:
    """Chấm thế cuối biến chính của các họ phổ biến (độ sâu ``profile_eval_depth``); bỏ qua họ đã chấm."""
    conn.executescript(PROFILE_SCHEMA)
    book = book or OpeningBook.from_files()
    depth = cfg.benchmark.profile_eval_depth
    done = {
        r[0]
        for r in conn.execute(
            "SELECT family FROM profile_evals WHERE depth = ? AND engine_version = ?", (depth, engine.version)
        )
    }
    count = 0
    for family in top_families(conn, cfg):
        if family in done:
            continue
        epd = mainline_epd(book, family)
        if epd is None:
            continue
        board = chess.Board(f"{epd} 0 1")
        lines = await engine.analyse(board, depth=depth, multipv=1)
        if not lines:
            continue
        score = lines[0].score
        cp = None if score.cp is None else (score.cp if board.turn == chess.WHITE else -score.cp)
        conn.execute(
            "INSERT OR REPLACE INTO profile_evals VALUES (?, ?, ?, ?, ?)",
            (family, epd, cp, depth, engine.version),
        )
        count += 1
    log(f"Đã chấm biến chính của {count} họ khai cuộc (độ sâu {depth})")
    return count


# --- gom ---------------------------------------------------------------------------------------------


def theory_branches(prefixes: list[str], cfg: AppConfig) -> tuple[int, int]:
    """Số nhánh lý thuyết do nước của Trắng / của Đen tạo ra trong ``profile_theory_plies`` ply đầu.

    Một nhánh = một nước được đi ở ít nhất ``profile_branch_share`` số ván, tại thế cờ mà có từ hai nước
    như vậy trở lên (thế cờ chỉ có một nước phổ biến không tính là rẽ nhánh).
    """
    n = len(prefixes)
    if not n:
        return 0, 0
    need = cfg.benchmark.profile_branch_share * n
    children: dict[tuple[str, ...], Counter[str]] = defaultdict(Counter)
    for p in prefixes:
        moves = p.split()
        for k, m in enumerate(moves):
            children[tuple(moves[:k])][m] += 1
    counts = [0, 0]  # Trắng, Đen
    for parent, kids in children.items():
        popular = sum(c >= need for c in kids.values())
        if popular >= 2:
            counts[len(parent) % 2] += popular
    return counts[0], counts[1]


def _shares(counter: Counter[str], total: int, top: int) -> list[dict[str, Any]]:
    return [{"move": k, "share": round(v / total, 3)} for k, v in counter.most_common(top)]


def profile_row(rows: list[sqlite3.Row], cfg: AppConfig) -> dict[str, Any]:
    b = cfg.benchmark
    n = len(rows)
    results = Counter(r["result"] for r in rows)
    structs: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        if r["structure"]:
            structs[r["structure"]].append(r["result"])
    with_struct = sum(len(v) for v in structs.values())
    top_structs = sorted(structs.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:3]
    breaks = {"w": Counter[str](), "b": Counter[str]()}
    for r in rows:
        for label in json.loads(r["breaks"]):
            side, _, sq = label.partition(":")
            breaks[side][sq if side == "w" else f"...{sq}"] += 1
    castling = Counter(r["castling"] for r in rows)
    early_plies = (b.profile_early_finish_move - 1) * 2
    return {
        "games": n,
        "white_win": round(results[1.0] / n, 4),
        "draw": round(results[0.5] / n, 4),
        "black_win": round(results[0.0] / n, 4),
        "structures": json.dumps(
            [
                {
                    "white": s.split("/")[0],
                    "black": s.split("/")[1],
                    "share": round(len(v) / with_struct, 3),
                    "white_score": round(sum(v) / len(v), 3),
                }
                for s, v in top_structs
            ]
        )
        if with_struct
        else None,
        "castling": json.dumps({k: round(castling[k] / n, 3) for k in CASTLING_KINDS}),
        "pawn_breaks": json.dumps(
            {
                "white": _shares(breaks["w"], n, b.profile_top_breaks),
                "black": _shares(breaks["b"], n, b.profile_top_breaks),
            }
        ),
        "avg_length": round(sum(r["plies"] for r in rows) / n / 2, 1),
        "early_finish": round(sum(r["plies"] <= early_plies for r in rows) / n, 4),
        "endgame_rate": round(sum(r["endgame"] for r in rows) / n, 4),
    }


def build_profiles(conn: sqlite3.Connection, cfg: AppConfig, db: sqlite3.Connection, *, log: Log) -> int:
    """Ghi ``opening_profiles`` vào ``db`` (một dòng 'all' và một dòng mỗi dải đủ ván); trả số dòng."""
    conn.executescript(PROFILE_SCHEMA)
    db.executescript(PROFILE_TABLE)
    families = top_families(conn, cfg)
    evals = {r[0]: r[1] for r in conn.execute("SELECT family, cp FROM profile_evals")}
    count = 0
    for family in families:
        rows = conn.execute("SELECT * FROM profile_games WHERE family = ?", (family,)).fetchall()
        ecos = sorted({r["eco"] for r in rows})
        eco_range = ecos[0] if len(ecos) == 1 else f"{ecos[0]}-{ecos[-1]}"
        groups: dict[str, list[sqlite3.Row]] = {"all": rows}
        for r in rows:
            groups.setdefault(r["band"], []).append(r)
        for band, grp in groups.items():
            if len(grp) < cfg.benchmark.profile_min_games:
                continue
            p = profile_row(grp, cfg)
            tw, tb = theory_branches([r["prefix"] for r in grp], cfg)
            db.execute(
                "INSERT INTO opening_profiles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    family,
                    eco_range,
                    band,
                    p["games"],
                    p["white_win"],
                    p["draw"],
                    p["black_win"],
                    p["structures"],
                    p["castling"],
                    p["pawn_breaks"],
                    p["avg_length"],
                    p["early_finish"],
                    p["endgame_rate"],
                    tw,
                    tb,
                    evals.get(family),
                ),
            )
            count += 1
    log(f"Đã ghi {count} dòng hồ sơ khai cuộc cho {len(families)} họ")
    return count
