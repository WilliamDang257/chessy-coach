"""Repertoire suy ra từ ván (M5, docs/technical-design.md mục “Repertoire suy ra từ ván”).

Duyệt ``repertoire.max_plies`` nửa nước đầu của mọi ván (trừ thể thức trong
``metrics.excluded_time_classes``); tại thế cờ người dùng phải đi, một nước thuộc repertoire nếu được đi từ
``min_times`` lần và chiếm từ ``min_share`` số lần gặp thế đó. Nút có ``engine_ok = 0`` (wp_drop trung vị vượt
ngưỡng inaccuracy, từ các ván đã phân tích) được nêu trên trang Cải thiện; thẻ ôn của nút đó
có đáp án là nước của engine.

Dòng có ``user_status`` (ghim/bỏ) và dòng người dùng tự thêm (``origin = 'user'``) không bị ghi đè hay xóa.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import sqlite3
import statistics
from collections import Counter, defaultdict
from collections.abc import Hashable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chess
import chess.pgn

from backend.core.config import AppConfig
from backend.core.errors import AppError
from backend.core.events import EventBus
from backend.db.database import connect, utcnow
from backend.openings.book import OpeningBook

log = logging.getLogger(__name__)
MAX_EXAMPLES = 3
SCORE = {"win": 1.0, "draw": 0.5, "loss": 0.0}


@dataclass
class Node:
    color: str
    epd: str
    ply: int
    move_uci: str
    times: int
    share: float
    score: float


_COMMENT = re.compile(r"\{[^}]*\}|;[^\n]*|\$\d+")
_NUMBER = re.compile(r"^\d+\.+")


def opening_moves(pgn: str, max_plies: int) -> list[chess.Move]:
    """Các nước đầu ván. Chỉ đọc phần đầu movetext (bỏ chú thích ``{%clk ...}``), nhanh hơn nhiều so với
    ``chess.pgn.read_game`` với PGN có đồng hồ. Có FEN riêng, biến phụ hay lỗi thì đọc bằng python-chess."""
    body = " ".join(line for line in pgn.splitlines() if not line.startswith("["))
    if "[FEN " in pgn or "(" in body:
        return _opening_moves_slow(pgn, max_plies)
    board = chess.Board()
    moves: list[chess.Move] = []
    for token in _COMMENT.sub(" ", body).split():
        token = _NUMBER.sub("", token)
        if not token or token in ("1-0", "0-1", "1/2-1/2", "*"):
            continue
        try:
            move = board.parse_san(token)
        except ValueError:
            return _opening_moves_slow(pgn, max_plies)
        board.push(move)
        moves.append(move)
        if len(moves) >= max_plies:
            break
    return moves


def _opening_moves_slow(pgn: str, max_plies: int) -> list[chess.Move]:
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None or game.board() != chess.Board():
        return []
    moves: list[chess.Move] = []
    for move in game.mainline_moves():
        moves.append(move)
        if len(moves) >= max_plies:
            break
    return moves


def collect_nodes(conn: sqlite3.Connection, cfg: AppConfig) -> list[Node]:
    rcfg = cfg.repertoire
    excluded = list(cfg.metrics.excluded_time_classes)
    marks = ",".join("?" * len(excluded)) or "''"
    rows = conn.execute(
        f"SELECT pgn, color, result FROM games WHERE time_class NOT IN ({marks})", excluded
    ).fetchall()
    # Khóa theo transposition key của python-chess (rẻ); EPD chỉ tính một lần cho mỗi thế cờ khác nhau.
    seen: dict[tuple[str, Hashable], Counter[str]] = defaultdict(Counter)
    epd_of: dict[Hashable, str] = {}
    first_ply: dict[tuple[str, Hashable], int] = {}
    scores: dict[tuple[str, Hashable, str], list[float]] = defaultdict(list)
    for r in rows:
        color = chess.WHITE if r["color"] == "white" else chess.BLACK
        board = chess.Board()
        for ply, move in enumerate(opening_moves(r["pgn"], rcfg.max_plies), start=1):
            if board.turn == color:
                pos = board._transposition_key()
                if pos not in epd_of:
                    epd_of[pos] = board.epd()
                key = (r["color"], pos)
                uci = move.uci()
                seen[key][uci] += 1
                first_ply[key] = min(first_ply.get(key, ply), ply)
                scores[(*key, uci)].append(SCORE[r["result"]])
            board.push(move)
    nodes: list[Node] = []
    for (side, pos), counter in seen.items():
        total = sum(counter.values())
        best, times = counter.most_common(1)[0]
        share = times / total
        if times >= rcfg.min_times and share >= rcfg.min_share:
            got = scores[(side, pos, best)]
            nodes.append(
                Node(side, epd_of[pos], first_ply[(side, pos)], best, times, share, sum(got) / len(got))
            )
    return nodes


def engine_verdict(
    conn: sqlite3.Connection, cfg: AppConfig, epd: str, move: str
) -> tuple[int | None, float | None, str | None]:
    """(engine_ok, wp_drop trung vị, nước tốt nhất) từ các lần người dùng đi nước này (ván đã phân tích)."""
    rows = conn.execute(
        "SELECT wp_drop, best_uci FROM move_analysis WHERE epd_before = ? AND move_uci = ? AND"
        " is_user_move = 1",
        (epd, move),
    ).fetchall()
    if not rows:
        return None, None, None
    drop = statistics.median(r["wp_drop"] for r in rows)
    ok = drop < cfg.classification.inaccuracy
    best = Counter(r["best_uci"] for r in rows if r["best_uci"] != move).most_common(1)
    return int(ok), round(drop, 2), (None if ok or not best else best[0][0])


def rebuild(conn: sqlite3.Connection, cfg: AppConfig) -> dict[str, int]:
    """Tính lại repertoire và thẻ ôn khai cuộc. Trả về số nút mới/cập nhật/xóa."""
    nodes = collect_nodes(conn, cfg)
    now = utcnow()
    keep: set[tuple[str, str]] = set()
    added = updated = 0
    conn.execute("BEGIN")
    try:
        for n in nodes:
            ok, drop, best = engine_verdict(conn, cfg, n.epd, n.move_uci)
            keep.add((n.color, n.epd))
            row = conn.execute(
                "SELECT id, user_status, origin FROM repertoire WHERE color = ? AND epd = ?", (n.color, n.epd)
            ).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO repertoire (color, epd, ply, move_uci, times, share, score, engine_ok,"
                    " wp_drop,"
                    " best_uci, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (n.color, n.epd, n.ply, n.move_uci, n.times, n.share, n.score, ok, drop, best, now),
                )
                added += 1
            elif row["user_status"] is None and row["origin"] == "inferred":
                conn.execute(
                    "UPDATE repertoire SET ply = ?, move_uci = ?, times = ?, share = ?, score = ?,"
                    " engine_ok = ?,"
                    " wp_drop = ?, best_uci = ?, updated_at = ? WHERE id = ?",
                    (n.ply, n.move_uci, n.times, n.share, n.score, ok, drop, best, now, row["id"]),
                )
                updated += 1
        stale = [
            r["id"]
            for r in conn.execute(
                "SELECT id, color, epd FROM repertoire WHERE user_status IS NULL AND origin = 'inferred'"
            )
            if (r["color"], r["epd"]) not in keep
        ]
        for rid in stale:
            conn.execute("DELETE FROM review_cards WHERE repertoire_id = ? AND reps = 0", (rid,))
            conn.execute("UPDATE review_cards SET suspended = 1 WHERE repertoire_id = ?", (rid,))
            conn.execute("DELETE FROM repertoire WHERE id = ?", (rid,))
        sync_opening_cards(conn)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"nodes": len(nodes), "added": added, "updated": updated, "removed": len(stale)}


def _answer(row: sqlite3.Row) -> str:
    """Đáp án thẻ: nước của người dùng, trừ khi engine nói nước đó yếu (khi đó là nước của engine)."""
    return str(row["best_uci"]) if row["engine_ok"] == 0 and row["best_uci"] else str(row["move_uci"])


def wants_card(row: sqlite3.Row) -> bool:
    """Thẻ ôn khai cuộc cho nút có nước quen dùng yếu theo engine, và nút người dùng ghim (muốn học)."""
    return bool(row["user_status"] != "removed" and (row["engine_ok"] == 0 or row["user_status"] == "pinned"))


def sync_opening_cards(conn: sqlite3.Connection) -> None:
    """Tạo/cập nhật thẻ ``opening`` theo ``wants_card``; nút không còn cần thẻ: xóa thẻ chưa ôn lần nào,
    tạm ẩn thẻ đã ôn (giữ lịch sử)."""
    now = utcnow()
    for r in conn.execute("SELECT * FROM repertoire").fetchall():
        if not wants_card(r):
            conn.execute("DELETE FROM review_cards WHERE repertoire_id = ? AND reps = 0", (r["id"],))
            conn.execute("UPDATE review_cards SET suspended = 1 WHERE repertoire_id = ?", (r["id"],))
            continue
        conn.execute(
            "INSERT INTO review_cards (fen, answer_moves, kind, source, repertoire_id, due, created_at)"
            " VALUES (?, ?, 'opening', 'app', ?, ?, ?) ON CONFLICT(repertoire_id) WHERE repertoire_id IS"
            " NOT NULL"
            " DO UPDATE SET answer_moves = excluded.answer_moves, suspended = 0",
            (f"{r['epd']} 0 1", json.dumps([_answer(r)]), r["id"], now, now),
        )


def node_json(row: sqlite3.Row) -> dict[str, Any]:
    board = chess.Board(f"{row['epd']} 0 1")
    move = chess.Move.from_uci(row["move_uci"])
    out: dict[str, Any] = {
        "id": row["id"],
        "color": row["color"],
        "fen": board.fen(),
        "ply": row["ply"],
        "move_uci": row["move_uci"],
        "move_san": board.san(move),
        "times": row["times"],
        "share": round(row["share"], 3),
        "score": round(row["score"], 3) if row["score"] is not None else None,
        "engine_ok": None if row["engine_ok"] is None else bool(row["engine_ok"]),
        "wp_drop": row["wp_drop"],
        "best_uci": row["best_uci"],
        "best_san": board.san(chess.Move.from_uci(row["best_uci"])) if row["best_uci"] else None,
        "origin": row["origin"],
        "user_status": row["user_status"],
    }
    return out


def list_nodes(conn: sqlite3.Connection, *, weak_only: bool = False) -> list[dict[str, Any]]:
    sql = "SELECT * FROM repertoire WHERE COALESCE(user_status, '') != 'removed'"
    if weak_only:
        sql += " AND engine_ok = 0"
    sql += " ORDER BY color DESC, ply, times DESC"
    return [node_json(r) for r in conn.execute(sql)]


def summary(conn: sqlite3.Connection, cfg: AppConfig) -> dict[str, Any]:
    """Số nút theo màu quân và theo đánh giá của engine, kèm ngưỡng suy luận để giao diện giải thích."""
    rows = conn.execute(
        "SELECT color, engine_ok, COUNT(*) AS n FROM repertoire WHERE COALESCE(user_status, '') != 'removed'"
        " GROUP BY color, engine_ok"
    ).fetchall()
    kinds = {1: "ok", 0: "weak", None: "unchecked"}
    out: dict[str, Any] = {k: 0 for k in ("white", "black", *kinds.values())}
    for r in rows:
        out[r["color"]] += r["n"]
        out[kinds[r["engine_ok"]]] += r["n"]
    rcfg = cfg.repertoire
    return out | {
        "min_times": rcfg.min_times,
        "min_share": rcfg.min_share,
        "max_move": (rcfg.max_plies + 1) // 2,
    }


def _examples(conn: sqlite3.Connection, epd: str, move: str) -> list[sqlite3.Row]:
    """Các ván gần nhất người dùng đi ``move`` tại thế cờ này (ván đã phân tích)."""
    return conn.execute(
        "SELECT g.id AS game_id, a.ply, g.pgn, g.played_at, g.result,"
        " CASE g.color WHEN 'white' THEN g.black_name ELSE g.white_name END AS opponent"
        " FROM move_analysis a JOIN games g ON g.id = a.game_id"
        " WHERE a.epd_before = ? AND a.move_uci = ? AND a.is_user_move = 1"
        " ORDER BY g.played_at DESC LIMIT ?",
        (epd, move, MAX_EXAMPLES),
    ).fetchall()


def weak_nodes(conn: sqlite3.Connection, book: OpeningBook) -> list[dict[str, Any]]:
    """Nước quen dùng bị engine đánh giá yếu, mất nhiều nhất (số lần × mức mất) lên đầu. Mỗi nút kèm các nước
    dẫn tới thế cờ, tên khai cuộc và ván ví dụ."""
    out = []
    for node in list_nodes(conn, weak_only=True):
        games = _examples(conn, " ".join(node["fen"].split()[:4]), node["move_uci"])
        line: list[str] = []
        name = None
        if games:
            moves = opening_moves(games[0]["pgn"], games[0]["ply"] - 1)
            board = chess.Board()
            for move in moves:
                line.append(board.san(move))
                board.push(move)
            name = book.tag(moves).name
        node |= {
            "line": line,
            "opening": name,
            "examples": [
                {k: g[k] for k in ("game_id", "ply", "played_at", "result", "opponent")} for g in games
            ],
        }
        out.append(node)
    out.sort(key=lambda n: -n["times"] * (n["wp_drop"] or 0))
    return out


def node_at(conn: sqlite3.Connection, epd: str) -> dict[str, Any] | None:
    """Nút repertoire tại thế cờ (cho ``lookup_knowledge``); None nếu thế này không thuộc repertoire."""
    row = conn.execute(
        "SELECT * FROM repertoire WHERE epd = ? AND COALESCE(user_status, '') != 'removed'", (epd,)
    ).fetchone()
    return None if row is None else node_json(row)


def set_status(conn: sqlite3.Connection, node_id: int, status: str | None) -> dict[str, Any]:
    """Ghim (job không ghi đè), bỏ (ẩn khỏi repertoire và tạm ẩn thẻ) hoặc trả về theo suy luận (None)."""
    cur = conn.execute("UPDATE repertoire SET user_status = ? WHERE id = ?", (status, node_id))
    if cur.rowcount == 0:
        raise AppError("repertoire_not_found", f"Không có nút repertoire #{node_id}", status=404)
    sync_opening_cards(conn)
    row = conn.execute("SELECT * FROM repertoire WHERE id = ?", (node_id,)).fetchone()
    return node_json(row)


class RepertoireService:
    """Tính lại repertoire sau mỗi lần đồng bộ (sự kiện ``sync_finished``) và khi khởi động, trong thread
    riêng với kết nối DB riêng. Đang tính mà có yêu cầu mới thì tính thêm một lần sau khi xong."""

    def __init__(self, db_path: Path, bus: EventBus, cfg: AppConfig) -> None:
        self._db_path = db_path
        self._cfg = cfg
        self._running = False
        self._again = False
        bus.subscribe("sync_finished", self.on_sync_finished)

    async def on_sync_finished(self, _data: dict[str, Any]) -> None:
        await self.refresh()

    async def refresh(self) -> None:
        if self._running:
            self._again = True
            return
        self._running = True
        try:
            while True:
                self._again = False
                await asyncio.to_thread(self._rebuild)
                if not self._again:
                    break
        finally:
            self._running = False

    def _rebuild(self) -> None:
        conn = connect(self._db_path)
        try:
            result = rebuild(conn, self._cfg)
        except Exception:
            log.exception("repertoire_failed")
            return
        finally:
            conn.close()
        log.info("repertoire_rebuilt", extra=result)
