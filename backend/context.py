"""Vòng đời app: khởi tạo và tắt mọi thành phần của backend.

Khởi động: mở DB (migration), nạp cây khai cuộc, khôi phục job dở dang, khởi động Stockfish B,
chạy hai job worker (làn đồng bộ riêng, làn còn lại cho phân tích và việc khác) và lịch đồng bộ
(khi mở app và mỗi ``sync.interval_hours``).
Tắt: dừng các worker sau việc đang làm, dừng hai tiến trình Stockfish, đóng DB.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from backend.coach.chat import ChatService
from backend.core.config import AppConfig
from backend.core.events import EventBus
from backend.core.jobs import JobQueue, JobWorker
from backend.core.secrets_store import LICHESS_TOKEN, SecretStore
from backend.core.updates import DownloadProgress, LastUpdate, UpdateInfo
from backend.db.access import Database
from backend.db.database import open_database
from backend.endgame.tablebase import Tablebase
from backend.engine.digest import get_digest
from backend.engine.live import LiveAnalyzer
from backend.engine.service import AnalysisService
from backend.engine.stockfish import EngineUnavailable, StockfishProcess
from backend.goals.gap import use_data_dir
from backend.goals.skills import SkillService
from backend.openings.book import OpeningBook, load_into_db
from backend.openings.repertoire import RepertoireService
from backend.profile.cards import sync_mistake_cards
from backend.puzzles.service import PuzzleImporter
from backend.study.content import DEFAULT_DIR as STUDY_DIR
from backend.study.content import StudyLibrary
from backend.study.quiz import QuizBuilder
from backend.sync.chesscom import ChessComSource
from backend.sync.lichess import LichessSource
from backend.sync.sync_service import SYNC_JOB, SyncService
from backend.tools.catalog import build_tools
from backend.tools.registry import ToolRegistry

log = logging.getLogger(__name__)


@dataclass
class AppContext:
    cfg: AppConfig
    data_dir: Path
    secrets: SecretStore
    token: str
    study_dir: Path = STUDY_DIR
    study_drafts: bool = False  # chạy --dev: hiện cả bài Study chưa duyệt
    conn: sqlite3.Connection = field(init=False)
    db: Database = field(init=False)  # đọc nặng ngoài vòng lặp sự kiện
    bus: EventBus = field(init=False)
    queue: JobQueue = field(init=False)
    handlers: dict[str, Any] = field(init=False)
    book: OpeningBook = field(init=False)
    engine_bg: StockfishProcess = field(init=False)
    engine_live: StockfishProcess = field(init=False)
    live: LiveAnalyzer = field(init=False)
    analysis: AnalysisService = field(init=False)
    skills: SkillService = field(init=False)
    sync: SyncService = field(init=False)
    lichess: LichessSource = field(init=False)
    http: httpx.AsyncClient = field(init=False)
    worker: JobWorker = field(init=False)
    sync_worker: JobWorker = field(init=False)
    tools: ToolRegistry = field(init=False)
    puzzles: PuzzleImporter = field(init=False)
    repertoire: RepertoireService = field(init=False)
    chat: ChatService = field(init=False)
    study: StudyLibrary = field(init=False)
    quiz: QuizBuilder | None = field(init=False, default=None)  # dựng khi cần, xem ``quiz_builder``
    tablebase: Tablebase = field(init=False)
    engine_error: str | None = None
    update_info: UpdateInfo | None = None  # kết quả kiểm tra bản mới, giữ trong phiên
    update_progress: DownloadProgress = field(default_factory=DownloadProgress)
    last_update: LastUpdate | None = None  # kết quả lần cập nhật ngay trước phiên này
    last_update_read: bool = False
    _tasks: list[asyncio.Task[None]] = field(default_factory=list)

    async def _on_game_analyzed(self, data: dict[str, Any]) -> None:
        """Tính sẵn game digest (chỉ đọc move_analysis và đi lại các nước) và tạo thẻ ôn cho sai lầm."""
        game_id = int(data["game_id"])
        try:
            get_digest(self.conn, self.cfg, game_id)
        except Exception:
            log.exception("Không tính được game digest cho ván %s", game_id)
        try:
            sync_mistake_cards(self.conn, self.cfg.review, game_id=game_id)
        except Exception:
            log.exception("Không tạo được thẻ ôn cho ván %s", game_id)

    def quiz_builder(self) -> QuizBuilder:
        """Dựng một lần cho mỗi thư viện bài học (mất khoảng nửa giây)."""
        if self.quiz is None or self.quiz.library is not self.study:
            self.quiz = QuizBuilder(self.study, self.book)
        return self.quiz

    async def start(self, *, run_background: bool = True) -> None:
        cfg = self.cfg
        self.conn = open_database(self.data_dir / "chesscoach.db")
        self.db = Database(self.data_dir / "chesscoach.db")
        use_data_dir(self.data_dir)  # bảng mức chuẩn mới nhất do công cụ dựng bảng xuất vào đây
        load_into_db(self.conn)
        sync_mistake_cards(self.conn, cfg.review)  # thẻ ôn cho sai lầm của các ván đã phân tích trước đó
        self.book = OpeningBook.from_db(self.conn)
        self.bus = EventBus()
        self.queue = JobQueue(self.conn, retry_delays_s=cfg.sync.retry_delays_s)
        self.queue.recover_interrupted()
        self.handlers = {}
        self.tools = ToolRegistry(build_tools(), cfg.tools)
        self.chat = ChatService(self)
        self.puzzles = PuzzleImporter(self.data_dir / "chesscoach.db", cfg)

        exe = cfg.engine.resolved_path()
        self.engine_bg = StockfishProcess(
            exe,
            threads=cfg.engine.background_threads(),
            hash_mb=cfg.engine.hash_mb,
            timeout_s=cfg.engine.request_timeout_s,
            name="background",
        )
        self.engine_live = StockfishProcess(
            exe,
            threads=cfg.engine.threads_live,
            hash_mb=cfg.engine.hash_mb,
            timeout_s=cfg.engine.request_timeout_s,
            name="live",
        )
        try:
            await self.engine_bg.start()
        except (EngineUnavailable, OSError) as exc:
            self.engine_error = str(exc)
            log.error("engine_unavailable", extra={"error": str(exc)})
        self.live = LiveAnalyzer(
            self.engine_live.protocol, max_updates_per_sec=cfg.engine.live_max_updates_per_sec
        )

        self.analysis = AnalysisService(self.conn, self.engine_bg, self.queue, self.bus, cfg, self.book)
        self.analysis.register(self.handlers)
        self.skills = SkillService(self.data_dir / "chesscoach.db", self.bus, cfg)
        self.bus.subscribe("game_analyzed", self._on_game_analyzed)
        self.repertoire = RepertoireService(self.data_dir / "chesscoach.db", self.bus, cfg)
        if self.engine_error is None:
            self.analysis.enqueue_recent()
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(30.0, read=120.0))
        self.study = StudyLibrary.load(self.study_dir, drafts=self.study_drafts)
        self.tablebase = Tablebase(self.conn, self.http, cfg.tablebase)
        self.lichess = LichessSource(self.http, cfg, token=self.secrets.get(LICHESS_TOKEN))
        self.sync = SyncService(
            self.conn,
            self.bus,
            self.queue,
            {"chesscom": ChessComSource(self.http, cfg), "lichess": self.lichess},
        )
        self.sync.register(self.handlers)
        # Hai làn trên cùng hàng đợi: đồng bộ (chỉ chờ mạng) không phải đợi ván đang phân tích xong.
        self.worker = JobWorker(self.queue, self.handlers, skip=(SYNC_JOB,))
        self.sync_worker = JobWorker(self.queue, self.handlers, only=(SYNC_JOB,))
        if run_background:
            self._tasks.append(asyncio.create_task(self.worker.run_forever(), name="job-worker"))
            self._tasks.append(asyncio.create_task(self.sync_worker.run_forever(), name="sync-worker"))
            self._tasks.append(asyncio.create_task(self._sync_scheduler(), name="sync-scheduler"))
            self._tasks.append(asyncio.create_task(self.repertoire.refresh(), name="repertoire"))
            self.puzzles.resume_pending()  # lần nạp kho puzzle dở dang trước khi tắt app

    async def _sync_scheduler(self) -> None:
        while True:
            self.sync.enqueue_all()
            await asyncio.sleep(self.cfg.sync.interval_hours * 3600)

    def set_lichess_token(self, token: str | None) -> None:
        self.secrets.set(LICHESS_TOKEN, token)
        self.lichess.set_token(token)

    def has_lichess_token(self) -> bool:
        return bool(self.secrets.get(LICHESS_TOKEN))

    async def stop(self) -> None:
        for name in ("worker", "sync_worker"):
            if hasattr(self, name):
                getattr(self, name).stop()
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._tasks.clear()
        if hasattr(self, "chat"):
            await self.chat.shutdown()
        if hasattr(self, "puzzles"):
            await self.puzzles.stop()
        for name in ("engine_live", "engine_bg"):
            if hasattr(self, name):
                await getattr(self, name).stop()
        if hasattr(self, "http"):
            await self.http.aclose()
        if hasattr(self, "db"):
            await asyncio.to_thread(self.db.close)
        if hasattr(self, "conn"):
            self.conn.close()
