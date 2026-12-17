"""Tiến trình Stockfish qua UCI (python-chess bản async), có watchdog.

App chạy tối đa hai tiến trình: A (trực tiếp: bảng phân tích, câu hỏi từ Claude) và
B (nền: phân tích ván). Mỗi tiến trình phục vụ tuần tự qua một khóa.
"""

from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chess
import chess.engine

from backend.goals.metrics import Score

log = logging.getLogger(__name__)
# Bản đóng gói là app cửa sổ: không để Stockfish (ứng dụng console) bật cửa sổ đen.
_POPEN_FLAGS: dict[str, Any] = (
    {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
)


class EngineUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Line:
    """Một biến của MultiPV: điểm từ góc nhìn bên đi và chuỗi nước."""

    score: Score
    pv: tuple[chess.Move, ...]
    depth: int | None = None  # độ sâu thực đạt được (có thể thấp hơn yêu cầu khi bị giới hạn thời gian)

    @property
    def move(self) -> chess.Move | None:
        return self.pv[0] if self.pv else None


def _to_score(pov: chess.engine.PovScore) -> Score:
    rel = pov.relative
    mate = rel.mate()
    if mate is not None:
        return Score(mate=mate)
    cp = rel.score()
    assert cp is not None
    return Score(cp=cp)


def lines_from_infos(infos: list[chess.engine.InfoDict]) -> list[Line]:
    out: list[Line] = []
    for info in infos:
        pov = info.get("score")
        pv = info.get("pv")
        if pov is None or not pv:
            continue
        depth = info.get("depth")
        out.append(Line(score=_to_score(pov), pv=tuple(pv), depth=int(depth) if depth is not None else None))
    return out


class StockfishProcess:
    def __init__(self, path: Path, *, threads: int, hash_mb: int, timeout_s: float, name: str) -> None:
        self._path = path
        self._threads = threads
        self._hash_mb = hash_mb
        self._timeout_s = timeout_s
        self._name = name
        self._engine: chess.engine.UciProtocol | None = None
        self._lock = asyncio.Lock()
        self.version = ""

    async def start(self) -> None:
        if not self._path.is_file():
            raise EngineUnavailable(f"Không tìm thấy Stockfish tại {self._path}")
        _, engine = await chess.engine.popen_uci(str(self._path), **_POPEN_FLAGS)
        await engine.configure({"Threads": self._threads, "Hash": self._hash_mb})
        self._engine = engine
        self.version = str(engine.id.get("name", "stockfish"))
        log.info("engine_started", extra={"engine": self._name, "version": self.version})

    async def stop(self) -> None:
        if self._engine is not None:
            try:
                await asyncio.wait_for(self._engine.quit(), timeout=5)
            except TimeoutError, chess.engine.EngineError, chess.engine.EngineTerminatedError:
                log.warning("engine_quit_failed", extra={"engine": self._name})
            self._engine = None

    async def protocol(self) -> chess.engine.UciProtocol:
        """Tiến trình UCI để phân tích trực tiếp (khởi động nếu chưa chạy hoặc đã chết)."""
        if self._engine is None or self._engine.returncode.done():
            self._engine = None
            await self.start()
        assert self._engine is not None
        return self._engine

    async def _restart(self) -> None:
        log.warning("engine_restart", extra={"engine": self._name})
        await self.stop()
        await self.start()

    async def analyse(
        self,
        board: chess.Board,
        *,
        depth: int,
        multipv: int,
        game_key: object | None = None,
        time_limit: float | None = None,
    ) -> list[Line]:
        """Phân tích tới ``depth`` (hoặc tới ``time_limit`` giây nếu đến trước: trả về kết quả ở độ sâu đã
        đạt); treo hoặc chết thì khởi động lại và thử lại đúng một lần."""
        async with self._lock:
            for attempt in (1, 2):
                if self._engine is None:
                    await self.start()
                assert self._engine is not None
                try:
                    infos = await asyncio.wait_for(
                        self._engine.analyse(
                            board,
                            chess.engine.Limit(depth=depth, time=time_limit),
                            multipv=multipv,
                            game=game_key,
                        ),
                        timeout=self._timeout_s,
                    )
                    return lines_from_infos(infos)
                except TimeoutError, chess.engine.EngineTerminatedError, chess.engine.EngineError:
                    if attempt == 2:
                        raise
                    await self._restart()
        raise AssertionError("unreachable")
