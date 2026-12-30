"""Kiểm nội dung Study: mọi đáp án phải khớp tablebase (≤ 7 quân) hoặc Stockfish và cây khai cuộc.

Không sửa bài; chỉ báo lỗi. Bài đạt thì ghi hash nội dung vào ``verified.json``.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

import chess

from backend.core.config import AppConfig
from backend.db.database import utcnow
from backend.endgame.tablebase import RANK, Result, TablebaseUnavailable, TbEntry
from backend.engine.stockfish import StockfishProcess
from backend.goals.metrics import win_probability
from backend.openings.book import OpeningBook
from backend.study.grading import san_line
from backend.study.models import (
    BestMoveClaim,
    Branch,
    ChoiceExercise,
    Exercise,
    Fact,
    FactsClaim,
    Lesson,
    LineExercise,
    MoveExercise,
    OpeningNameClaim,
    PlayoutExercise,
    WdlExercise,
)
from tools.study_builder.syzygy import LocalTablebase

BROAD_ANSWER = 0.5  # cảnh báo khi hơn nửa số nước hợp lệ đều đúng: bài không kiểm tra được gì
VERIFY_TIME_S = 10.0  # trần cho mỗi thế cờ; để rộng vì máy bận mà cắt sớm thì đánh giá nông và sai
FLIP: dict[Result, Result] = {"win": "loss", "draw": "draw", "loss": "win"}
CACHE_SCHEMA = """
CREATE TABLE IF NOT EXISTS tablebase_cache (
  fen TEXT PRIMARY KEY, body TEXT NOT NULL, fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS engine_cache (key TEXT PRIMARY KEY, body TEXT NOT NULL);
"""


@dataclass
class Report:
    lesson_id: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checks: dict[str, str] = field(default_factory=dict)


def open_cache(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, timeout=60)  # vài tiến trình verify dùng chung cache
    conn.row_factory = sqlite3.Row
    conn.executescript(CACHE_SCHEMA)
    return conn


def _board(fen: str) -> chess.Board:
    board = chess.Board(fen)
    if not board.is_valid():
        raise ValueError(f"FEN không hợp lệ: {fen}")
    return board


class Verifier:
    def __init__(
        self,
        cfg: AppConfig,
        tb: LocalTablebase,
        engine: StockfishProcess,
        book: OpeningBook,
        cache: sqlite3.Connection,
    ) -> None:
        self.cfg, self.tb, self.engine, self.book, self.cache = cfg, tb, engine, book, cache

    # --- nguồn đánh giá ---

    async def _wps(self, board: chess.Board, multipv: int) -> list[tuple[str, float]]:
        """Các nước tốt nhất và xác suất thắng của bên đi, theo Stockfish."""
        depth = self.cfg.study.verify_depth
        await self.engine.protocol()
        key = f"{board.epd()}|{depth}|{multipv}|{self.engine.version}"
        row = self.cache.execute("SELECT body FROM engine_cache WHERE key = ?", (key,)).fetchone()
        if row is None:
            lines = await self.engine.analyse(board, depth=depth, multipv=multipv, time_limit=VERIFY_TIME_S)
            body = [(x.pv[0].uci(), win_probability(x.score, self.cfg.winprob)) for x in lines]
            if not body:  # engine vừa khởi động lại: đừng lưu kết quả rỗng vào cache
                raise ValueError(f"Stockfish không trả kết quả cho {board.epd()}, chạy lại verify")
            self.cache.execute("INSERT OR REPLACE INTO engine_cache VALUES (?, ?)", (key, json.dumps(body)))
            return body
        return [(str(u), float(w)) for u, w in json.loads(row["body"])]

    async def drop(self, board: chess.Board, move: chess.Move) -> float:
        """Mức giảm xác suất thắng của ``move`` so với nước tốt nhất."""
        best_uci, best = (await self._wps(board, 1))[0]
        if move.uci() == best_uci:
            return 0.0
        after = board.copy()
        after.push(move)
        if after.is_checkmate():
            return 0.0
        if after.is_game_over():
            return max(0.0, best - 50.0)
        return max(0.0, best - (100.0 - (await self._wps(after, 1))[0][1]))

    async def facts(self, facts: list[Fact], where: str, r: Report) -> None:
        for f in facts:
            entry = await self.tb.probe(_board(f.fen))
            if entry.result != f.result:
                r.errors.append(f"{where}: {f.fen} ghi {f.result}, tablebase nói {entry.result}")

    # --- từng dạng bài; trả về nguồn kiểm chứng ---

    async def _choice(self, e: ChoiceExercise, r: Report) -> str:
        if e.fen:
            _board(e.fen)
        claim = e.claim
        if claim is None:
            r.warnings.append(f"{e.id}: câu trắc nghiệm không có claim, người duyệt phải tự kiểm")
            return "review"
        if isinstance(claim, FactsClaim):
            await self.facts(claim.facts, e.id, r)
            return "tablebase"
        if isinstance(claim, OpeningNameClaim):
            tag = self.book.tag(san_line(claim.moves))
            if tag.name != claim.name:
                r.errors.append(f"{e.id}: {claim.moves} có tên {tag.name}, không phải {claim.name}")
            answer = next(c for c in e.choices if c.id == e.answer)
            for text in (answer.text.vi, answer.text.en):
                if text not in claim.name:
                    r.errors.append(f"{e.id}: đáp án {text!r} không nằm trong tên {claim.name!r}")
            return "theory"
        assert isinstance(claim, BestMoveClaim)
        if e.fen is None or any(c.move is None for c in e.choices):
            r.errors.append(f"{e.id}: claim best_move cần fen và move ở mọi phương án")
            return "review"
        board = _board(e.fen)
        moves = {c.id: board.parse_san(c.move or "") for c in e.choices}
        if self.tb.supports(board):
            keeping = set((await self.tb.probe(board)).keeping())
            good = {cid for cid, m in moves.items() if m.uci() in keeping}
            method = "tablebase"
        else:
            limit = self.cfg.classification.inaccuracy
            good = {cid for cid, m in moves.items() if await self.drop(board, m) < limit}
            method = "stockfish"
        if good != {e.answer}:
            r.errors.append(f"{e.id}: phương án đúng theo {method} là {sorted(good)}, bài ghi {e.answer}")
        return method

    async def _move(self, e: MoveExercise, r: Report) -> str:
        board = _board(e.fen)
        accept = {board.parse_san(s).uci() for s in e.accept}
        legal = board.legal_moves.count()
        if len(accept) > legal * BROAD_ANSWER:
            r.warnings.append(f"{e.id}: {len(accept)}/{legal} nước đều đúng, bài quá dễ đoán")
        if self.tb.supports(board):
            entry = await self.tb.probe(board)
            keeping = set(entry.keeping())
            if entry.result == "loss":
                r.errors.append(f"{e.id}: thế cờ đã thua")
            if accept != keeping:
                san = sorted(board.san(chess.Move.from_uci(u)) for u in keeping)
                r.errors.append(f"{e.id}: nước giữ kết quả là {san}, bài ghi {sorted(e.accept)}")
            return "tablebase"
        limit = self.cfg.classification.inaccuracy
        lines = await self._wps(board, len(accept) + 1)
        best = lines[0][1]
        for uci, wp in lines:
            if uci not in accept and best - wp < limit:
                r.errors.append(f"{e.id}: {board.san(chess.Move.from_uci(uci))} cũng tốt nhưng không có")
        for uci in sorted(accept):
            loss = await self.drop(board, chess.Move.from_uci(uci))
            if loss >= limit:
                r.errors.append(f"{e.id}: {board.san(chess.Move.from_uci(uci))} mất {loss:.1f} điểm %")
        return "stockfish"

    async def _wdl(self, e: WdlExercise, r: Report) -> str:
        await self.facts([Fact(fen=e.fen, result=e.result)], e.id, r)
        return "tablebase"

    async def _playout(self, e: PlayoutExercise, r: Report) -> str:
        entry: TbEntry = await self.tb.probe(_board(e.fen))
        goal: Result = e.goal
        if entry.result != goal:
            r.errors.append(f"{e.id}: mục tiêu {goal}, tablebase nói {entry.result}")
        elif RANK[goal] == RANK["win"]:
            await self._winnable_in_time(e, r)
        return "tablebase"

    async def _winnable_in_time(self, e: PlayoutExercise, r: Report) -> None:
        """Đi theo nước đầu của tablebase cho cả hai bên phải xong trong ``max_moves``."""
        board = _board(e.fen)
        for _ in range(e.max_moves):
            move = chess.Move.from_uci((await self.tb.best(board)).moves[0].uci)
            board.push(move)
            if board.is_checkmate() or (e.finish == "promotion" and move.promotion):
                return
            board.push(chess.Move.from_uci((await self.tb.best(board)).moves[0].uci))
        r.errors.append(f"{e.id}: chơi tối ưu cũng không xong trong {e.max_moves} nước")

    async def _line(self, e: LineExercise, r: Report) -> str:
        moves = san_line(e.moves)
        tag = self.book.tag(moves)
        if tag.name != e.name:
            r.errors.append(f"{e.id}: biến có tên {tag.name!r}, bài ghi {e.name!r}")
        bad_notes = [p for p in e.notes if not 1 <= p <= len(moves)]
        if bad_notes:
            r.errors.append(f"{e.id}: ghi chú ở ply không tồn tại {bad_notes}")
        await self.opening_moves(e.id, moves, r, strict=e.color, reason=e.allow_reason)
        return "stockfish"

    async def opening_moves(
        self, where: str, moves: list[chess.Move], r: Report, *, strict: str, reason: str | None
    ) -> None:
        """Nước của bên ``strict`` mất điểm là lỗi; của bên kia là cảnh báo."""
        limit = self.cfg.classification.inaccuracy
        board = chess.Board()
        for ply, move in enumerate(moves, start=1):
            loss = await self.drop(board, move)
            if loss >= limit:
                text = f"{where}: nước {ply} {board.san(move)} mất {loss:.1f} điểm %"
                mine = (board.turn == chess.WHITE) == (strict == "white")
                (r.errors if mine and not reason else r.warnings).append(text)
            board.push(move)

    async def _overview(self, lesson: Lesson, r: Report) -> None:
        moves = san_line(lesson.overview.moves, chess.Board())
        side = next((s.orientation for s in lesson.sections if s.moves), "white")
        if moves:
            await self.opening_moves("tổng quan", moves, r, strict=side, reason=None)

    async def _sections(self, lesson: Lesson, r: Report) -> None:
        for i, s in enumerate(lesson.sections, start=1):
            where = f"phần {i}"
            await self.facts(s.facts, where, r)
            for a in s.asides:
                if a.kind == "story":
                    r.warnings.append(f"{where}: chuyện bên lề {a.title.vi!r}, người duyệt đối chiếu nguồn")
            for b in s.branches:
                await self._branch(_board(s.fen or chess.STARTING_FEN), b, where, r)
            if s.fen is None:
                await self.opening_moves(where, san_line(s.moves), r, strict=s.orientation, reason=None)
                continue
            board = _board(s.fen)
            for move in san_line(s.moves, board):
                if not await self._sound(board, move):
                    r.errors.append(f"{where}: {board.san(move)} làm đổi kết quả thế cờ")
                board.push(move)

    async def _branch(self, start: chess.Board, b: Branch, where: str, r: Report) -> None:
        """Kết quả ghi cho nước đầu (và ``also``) phải đúng; các nước sau đó không được làm đổi kết quả."""
        if not self.tb.supports(start):
            await self._engine_branch(start, b, where, r)
            return
        for san in [b.moves.split()[0], *b.also]:
            after = start.copy()
            after.push_san(san)
            actual = FLIP[(await self.tb.probe(after)).result]
            if actual != b.result:
                r.errors.append(f"{where}: nhánh {san} ghi {b.result}, tablebase nói {actual}")
        board = start.copy()
        for i, move in enumerate(san_line(b.moves, board)):
            if i and move.uci() not in (await self.tb.probe(board)).keeping():
                r.errors.append(f"{where}: nhánh {b.moves}: {board.san(move)} làm đổi kết quả thế cờ")
            board.push(move)

    async def _sound(self, board: chess.Board, move: chess.Move) -> bool:
        """Nước giữ kết quả (tablebase), hoặc không mất quá ngưỡng inaccuracy (Stockfish)."""
        if self.tb.supports(board):
            return move.uci() in (await self.tb.probe(board)).keeping()
        return await self.drop(board, move) < self.cfg.classification.inaccuracy

    async def _engine_branch(self, start: chess.Board, b: Branch, where: str, r: Report) -> None:
        """Quá 7 quân: nước đáp của đối phương phải tốt; mức mất của nước đang xét báo cho người duyệt."""
        if b.result is not None:
            r.errors.append(f"{where}: nhánh {b.moves} ghi kết quả nhưng tablebase không kiểm được")
        board = start.copy()
        for i, move in enumerate(san_line(b.moves, board)):
            san = board.san(move)
            if i == 0:
                loss = await self.drop(board, move)
                r.warnings.append(f"{where}: nhánh {san} mất {loss:.1f} điểm % theo Stockfish")
            elif board.turn != start.turn and not await self._sound(board, move):
                r.errors.append(f"{where}: nhánh {b.moves}: nước đáp {san} không tốt")
            board.push(move)

    async def lesson(self, lesson: Lesson, known: set[str]) -> Report:
        r = Report(lesson.id)
        for req in lesson.requires:
            if req not in known:
                r.warnings.append(f"requires: chưa có bài {req}")
        families = {n.name.split(":")[0].strip() for n in self.book.named_nodes()}
        for o in lesson.signals.openings:
            for f in o.families:
                if f not in families:
                    r.errors.append(f"signals: không có họ khai cuộc {f!r}")
        await self._guard("tổng quan", r, lambda: self._overview(lesson, r))
        await self._guard("bài giảng", r, lambda: self._sections(lesson, r))
        for e in lesson.exercises:
            await self._guard(e.id, r, lambda e=e: self._exercise(e, r))  # type: ignore[misc]
        return r

    async def _exercise(self, e: Exercise, r: Report) -> None:
        if isinstance(e, ChoiceExercise):
            r.checks[e.id] = await self._choice(e, r)
        elif isinstance(e, MoveExercise):
            r.checks[e.id] = await self._move(e, r)
        elif isinstance(e, WdlExercise):
            r.checks[e.id] = await self._wdl(e, r)
        elif isinstance(e, PlayoutExercise):
            r.checks[e.id] = await self._playout(e, r)
        else:
            r.checks[e.id] = await self._line(e, r)

    async def _guard(self, where: str, r: Report, run: Callable[[], Awaitable[None]]) -> None:
        try:
            await run()
        except ValueError as exc:
            r.errors.append(f"{where}: {exc}")
        except TablebaseUnavailable as exc:
            r.errors.append(f"{where}: không hỏi được tablebase ({exc})")


def verified_entry(
    digest: str, report: Report, cfg: AppConfig, engine_version: str | None
) -> dict[str, object]:
    return {
        "hash": digest,
        "checked_at": utcnow(),
        "engine": engine_version,
        "depth": cfg.study.verify_depth,
        "checks": report.checks,
    }
