"""Đọc ván đã lưu cho công cụ: nước đi, thế cờ trước mỗi nước, ký hiệu số nước."""

from __future__ import annotations

import io
import sqlite3
from dataclasses import dataclass

import chess
import chess.pgn

from backend.core.errors import AppError


@dataclass(frozen=True)
class LoadedGame:
    row: sqlite3.Row
    start: chess.Board
    moves: list[chess.Move]
    headers: dict[str, str]

    @property
    def user_color(self) -> chess.Color:
        return chess.WHITE if self.row["color"] == "white" else chess.BLACK

    def board_before(self, ply: int) -> chess.Board:
        """Thế cờ trước nước thứ ``ply`` (1 = nước đầu của Trắng)."""
        if not 1 <= ply <= len(self.moves):
            n = len(self.moves)
            raise AppError("invalid_ply", f"ply phải trong 1..{n}", details={"plies": n})
        board = self.start.copy()
        for move in self.moves[: ply - 1]:
            board.push(move)
        return board

    def sans(self) -> list[str]:
        board = self.start.copy()
        out = []
        for move in self.moves:
            out.append(board.san(move))
            board.push(move)
        return out


PGN_KEEP_HEADERS = ("White", "Black", "WhiteElo", "BlackElo", "Result", "TimeControl", "Termination", "Date")


def compact_pgn(game: LoadedGame) -> str:
    """PGN gọn: tag chính + nước đi SAN, không bình luận/đồng hồ."""
    headers = "".join(f'[{k} "{game.headers[k]}"]\n' for k in PGN_KEEP_HEADERS if k in game.headers)
    body = game.start.copy().variation_san(game.moves)
    return f"{headers}\n{body} {game.headers.get('Result', '*')}"


def load_game(conn: sqlite3.Connection, game_id: int) -> LoadedGame:
    row = conn.execute("SELECT * FROM games WHERE id = ?", (game_id,)).fetchone()
    if row is None:
        raise AppError("game_not_found", f"Không có ván #{game_id}", status=404)
    game = chess.pgn.read_game(io.StringIO(row["pgn"]))
    assert game is not None
    return LoadedGame(row, game.board(), list(game.mainline_moves()), dict(game.headers))


def move_number(ply: int) -> str:
    """Ký hiệu số nước: ply 23 -> "12.", ply 24 -> "12..."."""
    return f"{(ply + 1) // 2}." + ("" if ply % 2 else "..")


def parse_move(board: chess.Board, text: str) -> chess.Move:
    """Nước ở dạng UCI hoặc SAN; sai thì báo lỗi kèm vài nước hợp lệ để Claude sửa."""
    try:
        move = chess.Move.from_uci(text)
        if move in board.legal_moves:
            return move
    except ValueError:
        pass
    try:
        return board.parse_san(text)
    except ValueError as exc:
        legal = [board.san(m) for m in list(board.legal_moves)[:20]]
        raise AppError(
            "illegal_move", f"Nước {text} không hợp lệ ở thế cờ này", details={"legal_sample": legal}
        ) from exc


def parse_fen(fen: str) -> chess.Board:
    try:
        board = chess.Board(fen)
    except ValueError as exc:
        raise AppError("invalid_fen", f"FEN không hợp lệ: {exc}") from exc
    if not board.is_valid():
        raise AppError("invalid_fen", "FEN không phải thế cờ hợp lệ")
    return board
