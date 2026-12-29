"""Chấm bài tập Study: đáp án lấy từ nội dung đã kiểm; bài chơi với máy chấm từng nước bằng tablebase.

Playout khi không gọi được tablebase thì dùng Stockfish và ghi ``method = "engine"`` để giao diện nói rõ.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import chess

from backend.core.config import AppConfig
from backend.core.errors import AppError
from backend.endgame.tablebase import RANK, Result, Tablebase, TablebaseUnavailable
from backend.engine.stockfish import Line
from backend.goals.metrics import win_probability
from backend.openings.book import OpeningBook
from backend.study.models import ChoiceExercise, LineExercise, MoveExercise, PlayoutExercise, WdlExercise

Method = Literal["tablebase", "engine"]
SHOWN_MOVES = 3  # số nước đúng nêu ra khi người học đi sai


class Analyser(Protocol):
    async def analyse(
        self, board: chess.Board, *, depth: int, multipv: int, time_limit: float | None = None
    ) -> list[Line]: ...


@dataclass
class Step:
    """Kết quả một nước của playout/line. ``recorded``: lượt này có tính là một lần làm bài không."""

    status: Literal["continue", "done", "failed", "other_theory"]
    reason: str | None = None
    move_san: str | None = None
    reply: dict[str, str] | None = None
    good_moves: list[str] = field(default_factory=list)  # SAN
    note_ply: list[int] = field(default_factory=list)
    method: Method | None = None

    @property
    def recorded(self) -> bool:
        return self.status in ("done", "failed")

    def to_json(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "move_san": self.move_san,
            "reply": self.reply,
            "good_moves": self.good_moves,
            "method": self.method,
        }


def san_line(text: str, board: chess.Board | None = None) -> list[chess.Move]:
    """Chuỗi SAN -> nước; ném ValueError nếu có nước không hợp lệ."""
    b = board.copy() if board else chess.Board()
    moves = []
    for san in text.split():
        move = b.parse_san(san)
        moves.append(move)
        b.push(move)
    return moves


def accepted(exercise: MoveExercise) -> list[chess.Move]:
    board = chess.Board(exercise.fen)
    return [board.parse_san(san) for san in exercise.accept]


def grade_answer(exercise: ChoiceExercise | MoveExercise | WdlExercise, answer: str | None) -> bool:
    """``answer``: id phương án, UCI hoặc win/draw/loss; None = xem đáp án."""
    if answer is None:
        return False
    if isinstance(exercise, MoveExercise):
        return answer in {m.uci() for m in accepted(exercise)}
    if isinstance(exercise, WdlExercise):
        return answer == exercise.result
    return answer == exercise.answer


def solution(exercise: ChoiceExercise | MoveExercise | WdlExercise | PlayoutExercise | LineExercise) -> Any:
    if isinstance(exercise, MoveExercise):
        board = chess.Board(exercise.fen)
        return [{"uci": m.uci(), "san": board.san(m)} for m in accepted(exercise)]
    if isinstance(exercise, WdlExercise):
        return exercise.result
    if isinstance(exercise, ChoiceExercise):
        return exercise.answer
    if isinstance(exercise, LineExercise):
        return exercise.moves
    return None


def _replay(board: chess.Board, moves: list[str], move: str) -> chess.Move:
    """Đi lại các nước đã có lên ``board`` và trả về nước mới (đã kiểm hợp lệ, chưa đi)."""
    try:
        for uci in moves:
            m = chess.Move.from_uci(uci)
            if m not in board.legal_moves:
                raise ValueError(uci)
            board.push(m)
        new = chess.Move.from_uci(move)
        if new not in board.legal_moves:
            raise ValueError(move)
    except ValueError as exc:
        raise AppError("invalid_moves", f"Nước không hợp lệ: {exc}") from exc
    return new


@dataclass(frozen=True)
class _Position:
    result: Result  # theo góc nhìn bên phải đi
    keeping: list[str]  # UCI giữ kết quả, tốt nhất trước (engine: chỉ nước tốt nhất)
    method: Method


async def _engine_position(board: chess.Board, engine: Analyser, cfg: AppConfig) -> _Position:
    if board.is_checkmate():
        return _Position("loss", [], "engine")
    if board.is_game_over(claim_draw=False):
        return _Position("draw", [], "engine")
    s = cfg.study
    lines = await engine.analyse(board, depth=s.engine_depth, multipv=1, time_limit=s.engine_time_s)
    if not lines:
        raise AppError("study_no_judge", "Không chấm được nước này: thiếu tablebase và engine", status=503)
    wp = win_probability(lines[0].score, cfg.winprob)
    result: Result = "win" if wp >= s.engine_win_wp else "loss" if wp <= 100 - s.engine_win_wp else "draw"
    return _Position(result, [lines[0].pv[0].uci()], "engine")


async def _position(board: chess.Board, tb: Tablebase, engine: Analyser, cfg: AppConfig) -> _Position:
    try:
        entry = await tb.probe(board)
        return _Position(entry.result, entry.keeping(), "tablebase")
    except TablebaseUnavailable:
        try:
            return await _engine_position(board, engine, cfg)
        except AppError:
            raise
        except Exception as exc:  # engine chưa cài hoặc chết
            raise AppError(
                "study_no_judge", "Không chấm được nước này: thiếu tablebase và engine", status=503
            ) from exc


_FLIP: dict[Result, Result] = {"win": "loss", "draw": "draw", "loss": "win"}


def _choose_reply(board: chess.Board, pos: _Position, plan: list[str]) -> chess.Move:
    """Nước của máy: theo ``plan`` nếu vẫn giữ kết quả, không thì nước chống đỡ tốt nhất chưa lặp thế cờ."""
    played = {m.uci() for m in board.move_stack}
    for uci in plan:
        if uci in pos.keeping and uci not in played:
            return chess.Move.from_uci(uci)
    for uci in pos.keeping:
        move = chess.Move.from_uci(uci)
        board.push(move)
        repeated = board.is_repetition(2)
        board.pop()
        if not repeated:
            return move
    return chess.Move.from_uci(pos.keeping[0])


async def playout_step(
    exercise: PlayoutExercise,
    moves: list[str],
    move: str,
    *,
    tb: Tablebase,
    engine: Analyser,
    cfg: AppConfig,
) -> Step:
    """Chấm nước mới của người học; còn đạt mục tiêu thì kèm nước đáp của máy."""
    board = chess.Board(exercise.fen)
    new = _replay(board, moves, move)
    san = board.san(new)
    before = board.copy()
    board.push(new)
    after = await _position(board, tb, engine, cfg)
    mine = _FLIP[after.result]
    if RANK[mine] < RANK[exercise.goal]:
        best = await _position(before, tb, engine, cfg)
        good = [before.san(chess.Move.from_uci(u)) for u in best.keeping[:SHOWN_MOVES] if u != move]
        return Step("failed", "result_lost", san, good_moves=good, method=after.method)

    user_moves = (len(moves) + 2) // 2
    if board.is_checkmate():
        return Step("done", "checkmate", san, method=after.method)
    if exercise.goal == "win":
        if exercise.finish == "promotion" and new.promotion is not None:
            return Step("done", "promotion", san, method=after.method)
        if board.is_repetition(3):
            return Step("failed", "repetition", san, method=after.method)
        if user_moves >= exercise.max_moves:
            return Step("failed", "too_slow", san, method=after.method)
    elif board.is_game_over(claim_draw=False) or board.is_repetition(3) or user_moves >= exercise.max_moves:
        return Step("done", "held", san, method=after.method)

    reply = _choose_reply(board, after, exercise.plan)
    reply_json = {"uci": reply.uci(), "san": board.san(reply)}
    board.push(reply)
    if exercise.goal == "draw" and (board.is_game_over(claim_draw=False) or board.is_repetition(3)):
        return Step("done", "held", san, reply=reply_json, method=after.method)
    return Step("continue", None, san, reply=reply_json, method=after.method)


def line_lead(exercise: LineExercise) -> list[str]:
    """Các nước app đi trước lượt đầu của người học (UCI)."""
    moves = san_line(exercise.moves)
    return [moves[0].uci()] if exercise.color == "black" else []


def line_step(exercise: LineExercise, moves: list[str], move: str, book: OpeningBook) -> Step:
    """So nước mới với biến. Nước khác mà thế cờ vẫn có trong cây khai cuộc: báo, không tính sai."""
    expected = san_line(exercise.moves)
    board = chess.Board()
    new = _replay(board, moves, move)
    ply = len(moves)
    if [m.uci() for m in expected[:ply]] != moves or ply >= len(expected):
        raise AppError("invalid_moves", "Các nước đã đi không khớp biến")
    san = board.san(new)
    if new != expected[ply]:
        right = board.san(expected[ply])
        board.push(new)
        if book.lookup(board) is not None:
            return Step("other_theory", None, san)
        return Step("failed", "off_line", san, good_moves=[right])
    board.push(new)
    if ply + 1 >= len(expected):
        return Step("done", "line_complete", san, note_ply=[ply + 1])
    reply = expected[ply + 1]
    reply_json = {"uci": reply.uci(), "san": board.san(reply)}
    done = ply + 2 >= len(expected)
    return Step(
        "done" if done else "continue",
        "line_complete" if done else None,
        san,
        reply=reply_json,
        note_ply=[ply + 1, ply + 2],
    )
