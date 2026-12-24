"""M4: phân tích nền các ván (Stockfish B), nối với hàng đợi việc và event bus."""

from __future__ import annotations

import logging
import re
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import chess

from backend.core.config import AppConfig
from backend.core.events import EventBus
from backend.core.jobs import JobQueue
from backend.engine.analysis import Analyse, analyse_game, parse_pgn
from backend.engine.stockfish import Line
from backend.engine.store import save_analysis
from backend.goals.metrics import initial_time_ms
from backend.openings.book import OpeningBook, tag_game

log = logging.getLogger(__name__)

ANALYZE_JOB = "analyze"
ANALYZE_PRIORITY = 3  # tự động (sau đồng bộ, nhập PGN)
USER_PRIORITY = 1  # người dùng mở ván / bấm phân tích lại: trước cả đồng bộ (2)


class Engine(Protocol):
    version: str

    async def analyse(
        self,
        board: chess.Board,
        *,
        depth: int,
        multipv: int,
        game_key: object | None = None,
        time_limit: float | None = None,
    ) -> list[Line]: ...


_TIME_CONTROL = re.compile(r'^\[TimeControl "([^"]*)"\]', re.MULTILINE)


def pgn_time_control(pgn: str) -> str | None:
    """Giá trị header ``TimeControl`` của PGN (đọc nhanh, không parse cả ván)."""
    m = _TIME_CONTROL.search(pgn)
    return m.group(1) if m else None


class AnalysisService:
    def __init__(
        self,
        conn: sqlite3.Connection,
        engine: Engine,
        queue: JobQueue,
        bus: EventBus,
        cfg: AppConfig,
        book: OpeningBook | None = None,
    ) -> None:
        self._conn = conn
        self._engine = engine
        self._queue = queue
        self._bus = bus
        self._cfg = cfg
        self._book = book
        # Tiến độ các ván đang phân tích (chỉ trong bộ nhớ): game_id -> {stage, done, total}
        self.progress: dict[int, dict[str, Any]] = {}

    def register(self, handlers: dict[str, Any]) -> None:
        handlers[ANALYZE_JOB] = self.handle_job
        self._bus.subscribe("game_synced", self.on_game_synced)
        self._bus.subscribe("sync_finished", self.on_sync_finished)

    def dedupe_key(self, game_id: int) -> str:
        return f"analyze:{game_id}:{self._engine.version}"

    def enqueue(self, game_id: int, priority: int = ANALYZE_PRIORITY) -> int | None:
        return self._queue.enqueue(
            ANALYZE_JOB, {"game_id": game_id}, dedupe_key=self.dedupe_key(game_id), priority=priority
        )

    async def on_game_synced(self, data: dict[str, Any]) -> None:
        # Ván nhập tay: người dùng chủ động đưa vào nên phân tích luôn. Ván đồng bộ có thể là hàng nghìn ván
        # lịch sử: chỉ phân tích các ván gần nhất khi đồng bộ xong (enqueue_recent).
        if data.get("source") == "import":
            self.enqueue(int(data["game_id"]))

    async def on_sync_finished(self, _data: dict[str, Any]) -> None:
        self.enqueue_recent()

    def enqueue_recent(self) -> int:
        """Xếp phân tích ``analysis.auto_recent_games`` ván được tính chỉ số gần nhất chưa phân tích,
        mới nhất trước. Ván lỗi không tự xếp lại (tránh lặp); ván trùng job đang chờ được bỏ qua.

        Chỉ xét ván chơi trong ``analysis.auto_max_age_days`` ngày gần đây và có thời gian ban đầu mỗi bên
        >= ``analysis.auto_min_base_s`` (theo ``TimeControl`` trong PGN; ván không rõ thời gian bị bỏ qua
        khi có lọc).

        Job tự động đang chờ của ván đồng bộ nằm ngoài N ván đó (ví dụ sau khi giảm N) bị gỡ khỏi hàng đợi;
        job người dùng yêu cầu (ưu tiên cao hơn) và ván nhập PGN được giữ."""
        acfg = self._cfg.analysis
        rows: list[sqlite3.Row] = []
        min_played = (
            (datetime.now(UTC) - timedelta(days=acfg.auto_max_age_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
            if acfg.auto_max_age_days > 0
            else ""
        )
        cursor = self._conn.execute(
            "SELECT id, analysis_status, pgn FROM games WHERE counts_for_metrics = 1 AND played_at >= ?"
            " ORDER BY played_at DESC, id DESC",
            (min_played,),
        )
        for row in cursor:
            if len(rows) >= acfg.auto_recent_games:
                break
            if acfg.auto_min_base_s > 0:
                base = initial_time_ms(pgn_time_control(row["pgn"]))
                if base is None or base < acfg.auto_min_base_s * 1000:
                    continue
            rows.append(row)
        cursor.close()
        keep = [int(r["id"]) for r in rows]
        dropped = self._conn.execute(
            "DELETE FROM jobs WHERE kind = ? AND status = 'queued' AND priority >= ?"
            " AND json_extract(payload, '$.game_id') IN (SELECT id FROM games WHERE source = 'sync')"
            f" AND json_extract(payload, '$.game_id') NOT IN ({','.join('?' * len(keep)) or 'NULL'})",
            (ANALYZE_JOB, ANALYZE_PRIORITY, *keep),
        ).rowcount
        if dropped:
            log.info("analysis_auto_dequeued", extra={"count": dropped})
        queued = 0
        for row in rows:
            if row["analysis_status"] == "pending" and self.enqueue(int(row["id"])) is not None:
                queued += 1
        if queued:
            log.info("analysis_auto_queued", extra={"count": queued})
        return queued

    async def handle_job(self, payload: dict[str, Any]) -> None:
        await self.analyze(int(payload["game_id"]))

    async def analyze(self, game_id: int) -> None:
        row = self._conn.execute("SELECT pgn, color FROM games WHERE id = ?", (game_id,)).fetchone()
        if row is None:
            raise LookupError(f"game_not_found: {game_id}")
        self._conn.execute("UPDATE games SET analysis_status = 'running' WHERE id = ?", (game_id,))
        try:
            parsed = parse_pgn(row["pgn"])
            if self._book is not None:
                tag_game(self._conn, self._book, game_id, parsed.moves)
            user_color = chess.WHITE if row["color"] == "white" else chess.BLACK
            game_key = object()  # ván mới => Stockfish nhận ucinewgame

            def capped(time_limit: float) -> Analyse:
                async def run(board: chess.Board, depth: int, multipv: int) -> list[Line]:
                    return await self._engine.analyse(
                        board, depth=depth, multipv=multipv, game_key=game_key, time_limit=time_limit
                    )

                return run

            result = await analyse_game(
                parsed,
                user_color=user_color,
                analyse=capped(self._cfg.engine.max_time_per_position_s),
                analyse_display=capped(self._cfg.engine.display_time_per_position_s),
                engine_version=self._engine.version,
                cfg=self._cfg,
                on_progress=lambda stage, done, total: self.progress.__setitem__(
                    game_id, {"stage": stage, "done": done, "total": total}
                ),
            )
            save_analysis(self._conn, game_id, result)
        except Exception:
            self._conn.execute("UPDATE games SET analysis_status = 'failed' WHERE id = ?", (game_id,))
            raise
        finally:
            self.progress.pop(game_id, None)
        log.info("game_analyzed", extra={"game_id": game_id})
        await self._bus.publish("game_analyzed", {"game_id": game_id})
