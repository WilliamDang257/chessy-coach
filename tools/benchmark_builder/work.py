"""Ba bước của benchmark builder, ghi vào một file làm việc SQLite để chạy dở rồi chạy tiếp được.

1. ``sample``: lấy ván mẫu theo dải Elo và thể thức từ kho Lichess.
2. ``analyse``: phân tích từng ván bằng đúng lượt đo chỉ số của app (Stockfish, độ sâu đo, MultiPV),
   lưu số liệu ván cho cả hai màu quân. Ván đã xong không phân tích lại.
3. ``build``: gộp thành ``benchmarks.sqlite`` (p25/trung vị/p75 trên cửa sổ ``metrics.window_games`` ván,
   cùng thang với chỉ số của người dùng), kèm ``engine_version``, ``depth``, ``metrics_version``.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict
from pathlib import Path
from typing import Any

import chess
import chess.engine

from backend.core.config import AppConfig
from backend.db.database import utcnow
from backend.engine.analysis import build_rows, evaluate_positions, parse_pgn
from backend.engine.stockfish import Line, StockfishProcess
from backend.goals.gap import band_min_for
from backend.goals.metrics import METRICS_VERSION, GameStats, bootstrap, initial_time_ms
from backend.goals.skills import stats_from_rows
from backend.openings.book import OpeningBook
from tools.benchmark_builder.profiles import PROFILE_SCHEMA, PROFILE_TABLE, build_profiles
from tools.benchmark_builder.stream import Candidate, accept, iter_games, text_chunks

Log = Callable[[str], None]

WORK_SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
  id            INTEGER PRIMARY KEY,
  source        TEXT NOT NULL,
  site          TEXT NOT NULL UNIQUE,
  band          TEXT NOT NULL,
  time_class    TEXT NOT NULL,
  white_elo     INTEGER NOT NULL,
  black_elo     INTEGER NOT NULL,
  pgn           TEXT NOT NULL,
  status        TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','done','failed')),
  stats_white   TEXT,
  stats_black   TEXT,
  engine_version TEXT,
  depth         INTEGER,
  seconds       REAL,
  error         TEXT
);
CREATE INDEX IF NOT EXISTS idx_samples_status ON samples(status, band);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

BENCH_SCHEMA = """
CREATE TABLE benchmarks (
  source          TEXT NOT NULL,
  band            TEXT NOT NULL,
  time_class      TEXT NOT NULL,
  metric          TEXT NOT NULL,
  phase           TEXT NOT NULL DEFAULT 'all',
  p25 REAL, median REAL NOT NULL, p75 REAL,
  n_games         INTEGER NOT NULL,
  engine_version  TEXT NOT NULL,
  depth           INTEGER NOT NULL,
  metrics_version INTEGER NOT NULL,
  PRIMARY KEY (band, time_class, metric, phase)
);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def open_work(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(WORK_SCHEMA)
    return conn


def source_label(source: str) -> str:
    """``lichess_db_standard_rated_2025-01.pgn.zst`` -> ``lichess-db-2025-01``."""
    name = source.rstrip("/").split("/")[-1].split("?")[0]
    for part in name.replace(".", "_").split("_"):
        if len(part) == 7 and part[4] == "-" and part[:4].isdigit():
            return f"lichess-db-{part}"
    return name


# --- 1. Lấy mẫu -------------------------------------------------------------------------------------


def quotas(
    conn: sqlite3.Connection,
    cfg: AppConfig,
    time_classes: Iterable[str],
    per_band: int | None = None,
    elo: tuple[int, int] | None = None,
) -> dict[tuple[str, str], int]:
    """Số ván còn thiếu cho mỗi (dải, thể thức); bỏ dải dưới ``time_class_band_min`` của thể thức.

    ``per_band`` thay ``games_per_band``; ``elo`` = [thấp, cao) chỉ lấy các dải nằm trong khoảng đó."""
    b = cfg.benchmark
    have = {
        (r["band"], r["time_class"]): r["n"]
        for r in conn.execute("SELECT band, time_class, COUNT(*) AS n FROM samples GROUP BY 1, 2")
    }
    out = {}
    for low in range(b.band_min, b.band_max, b.band_width):
        for tc in time_classes:
            if low < band_min_for(tc, cfg) or (elo and not elo[0] <= low < elo[1]):
                continue
            key = (f"{low}-{low + b.band_width}", tc)
            out[key] = max(0, (per_band or b.games_per_band) - have.get(key, 0))
    return out


def sample(
    conn: sqlite3.Connection,
    cfg: AppConfig,
    *,
    source: str,
    time_classes: Iterable[str],
    max_games: int,
    log: Log,
    games: Iterable[str] | None = None,
    per_band: int | None = None,
    elo: tuple[int, int] | None = None,
) -> int:
    """Đọc kho ván tới khi đủ mẫu mọi dải hoặc đã xem ``max_games`` ván; trả số ván mới lấy."""
    need = quotas(conn, cfg, time_classes, per_band, elo)
    label = source_label(source)
    stream = games if games is not None else iter_games(text_chunks(source, cfg.sync.user_agent))
    seen = added = 0
    started = time.monotonic()
    for text in stream:
        seen += 1
        if seen % 200_000 == 0:
            left = sum(need.values())
            log(f"Đã xem {seen:,} ván, lấy {added}, còn thiếu {left} ({time.monotonic() - started:.0f} s)")
        if seen > max_games or not any(need.values()):
            break
        cand: Candidate | None = accept(text, cfg)
        if cand is None or need.get((cand.band, cand.time_class), 0) <= 0:
            continue
        cur = conn.execute(
            "INSERT OR IGNORE INTO samples (source, site, band, time_class, white_elo, black_elo, pgn)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (label, cand.site, cand.band, cand.time_class, cand.white_elo, cand.black_elo, cand.pgn),
        )
        if cur.rowcount:
            need[(cand.band, cand.time_class)] -= 1
            added += 1
    missing = {k: v for k, v in need.items() if v}
    if missing:
        log(f"Chưa đủ mẫu (đã xem {seen:,} ván): {missing}")
    return added


# --- 2. Phân tích -----------------------------------------------------------------------------------


def _result_for(color: chess.Color, result: str) -> str:
    if result == "1/2-1/2":
        return "draw"
    white_won = result == "1-0"
    return "win" if white_won == (color == chess.WHITE) else "loss"


async def stats_for_sample(
    pgn: str,
    *,
    analyse: Callable[[chess.Board, int, int], Any],
    book: OpeningBook,
    cfg: AppConfig,
) -> tuple[GameStats, GameStats, int]:
    """Số liệu ván cho Trắng và Đen từ một lượt đo; trả kèm độ sâu thấp nhất thực đạt."""
    parsed = parse_pgn(pgn)
    evals, positions, reached = await evaluate_positions(parsed, analyse=analyse, cfg=cfg)
    tag = book.tag(parsed.moves, parsed.start)
    termination = "timeout" if parsed.headers.get("Termination") == "Time forfeit" else None
    initial = initial_time_ms(parsed.headers.get("TimeControl"))
    out = []
    for color in (chess.WHITE, chess.BLACK):
        rows = build_rows(
            parsed.moves, evals, user_color=color, clocks_ms=parsed.clocks_ms, cfg=cfg, start=parsed.start
        )
        out.append(
            stats_from_rows(
                rows,
                positions,
                result=_result_for(color, parsed.headers.get("Result", "")),
                termination=termination,
                left_theory_ply=tag.left_theory_ply,
                initial_ms=initial,
                cfg=cfg,
            )
        )
    return out[0], out[1], reached


async def analyse_samples(
    conn: sqlite3.Connection,
    cfg: AppConfig,
    *,
    workers: int,
    threads: int,
    limit: int | None,
    log: Log,
    engine_factory: Callable[[int], Any] | None = None,
    time_classes: list[str] | None = None,
    per_band: int | None = None,
    on_progress: Callable[[int, int], None] | None = None,
    high_first: bool = False,
    elo_first: tuple[int, int] | None = None,
) -> int:
    """Phân tích ván ``pending``, xen kẽ các dải để dừng giữa chừng vẫn có số liệu cân đối.

    ``time_classes`` chỉ lấy các thể loại này; ``per_band`` dừng một dải khi số ván đã xong
    cộng ván sắp phân tích đạt mức đó (để chạy bản nhỏ trước, bổ sung sau). ``high_first``: làm hết
    dải Elo cao trước rồi mới xuống dải thấp (trong một dải vẫn xen kẽ các thể thức). ``elo_first`` =
    [thấp, cao): làm các dải trong khoảng này trước (xen kẽ), rồi tới các dải gần khoảng này nhất.
    """
    where = ["status = 'pending'"]
    params: list[Any] = []
    if time_classes:
        where.append(f"time_class IN ({','.join('?' * len(time_classes))})")
        params.extend(time_classes)
    sql = (
        "SELECT id, pgn FROM (SELECT s.id, s.pgn, s.band,"
        " ROW_NUMBER() OVER (PARTITION BY s.band, s.time_class ORDER BY s.id) AS k,"
        " (SELECT COUNT(*) FROM samples d WHERE d.status = 'done'"
        "  AND d.band = s.band AND d.time_class = s.time_class) AS done"
        f" FROM samples s WHERE {' AND '.join(where)})"
    )
    if per_band is not None:
        sql += " WHERE k + done <= ?"
        params.append(per_band)
    band_low = "CAST(substr(band, 1, instr(band, '-') - 1) AS INTEGER)"
    if elo_first:
        low, high = elo_first
        sql += f" ORDER BY MAX(0, ? - {band_low}, {band_low} + ? - ?), k, id"
        params.extend([low, cfg.benchmark.band_width, high])
    else:
        sql += f" ORDER BY {band_low} DESC, k, id" if high_first else " ORDER BY k, id"
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    pending = conn.execute(sql, params).fetchall()
    if not pending:
        log("Không còn ván nào cần phân tích.")
        return 0
    book = OpeningBook.from_files()
    queue: asyncio.Queue[sqlite3.Row] = asyncio.Queue()
    for row in pending:
        queue.put_nowait(row)
    total = len(pending)
    done = 0
    started = time.monotonic()
    if on_progress:
        on_progress(0, total)

    def make_engine(k: int) -> Any:
        if engine_factory is not None:
            return engine_factory(k)
        return StockfishProcess(
            cfg.engine.resolved_path(),
            threads=threads,
            hash_mb=cfg.engine.hash_mb,
            timeout_s=cfg.engine.request_timeout_s,
            name=f"bench{k}",
        )

    async def worker(k: int) -> None:
        nonlocal done
        engine = make_engine(k)
        await engine.start()
        try:
            while not queue.empty():
                row = queue.get_nowait()
                game_key = object()

                async def analyse(
                    board: chess.Board, depth: int, multipv: int, key: object = game_key
                ) -> list[Line]:
                    lines: list[Line] = await engine.analyse(
                        board,
                        depth=depth,
                        multipv=multipv,
                        game_key=key,
                        time_limit=cfg.engine.max_time_per_position_s,
                    )
                    return lines

                t0 = time.monotonic()
                try:
                    white, black, reached = await stats_for_sample(
                        row["pgn"], analyse=analyse, book=book, cfg=cfg
                    )
                except (ValueError, RuntimeError) as exc:
                    conn.execute(
                        "UPDATE samples SET status = 'failed', error = ? WHERE id = ?", (str(exc), row["id"])
                    )
                    continue
                except (TimeoutError, chess.engine.EngineError) as exc:
                    # Stockfish treo cả lần thử lại: bỏ ván này, khởi động lại engine, làm tiếp ván sau.
                    conn.execute(
                        "UPDATE samples SET status = 'failed', error = ? WHERE id = ?",
                        (f"engine: {type(exc).__name__}", row["id"]),
                    )
                    log(f"ván {row['id']}: engine treo ({type(exc).__name__}), bỏ qua")
                    await engine.stop()
                    await engine.start()
                    continue
                secs = time.monotonic() - t0
                conn.execute(
                    "UPDATE samples SET status = 'done', stats_white = ?, stats_black = ?,"
                    " engine_version = ?, depth = ?, seconds = ?, error = NULL WHERE id = ?",
                    (
                        json.dumps(asdict(white)),
                        json.dumps(asdict(black)),
                        engine.version,
                        reached,
                        secs,
                        row["id"],
                    ),
                )
                done += 1
                elapsed = time.monotonic() - started
                eta = elapsed / done * (total - done)
                log(f"{done}/{total} ván · {secs:.0f} s/ván · còn khoảng {eta / 3600:.1f} giờ")
                if on_progress:
                    on_progress(done, total)
        finally:
            await engine.stop()

    await asyncio.gather(*(worker(k) for k in range(workers)))
    return done


# --- 3. Dựng bảng mức chuẩn -------------------------------------------------------------------------


def _stats(raw: str) -> GameStats:
    return GameStats(**json.loads(raw))


def build(conn: sqlite3.Connection, cfg: AppConfig, out: Path, *, log: Log) -> int:
    """Ghi ``benchmarks.sqlite`` mới (mức chuẩn + hồ sơ khai cuộc); trả số dòng mức chuẩn."""
    conn.executescript(PROFILE_SCHEMA)
    has_profiles = conn.execute("SELECT 1 FROM profile_games LIMIT 1").fetchone() is not None
    has_samples = conn.execute("SELECT 1 FROM samples WHERE status = 'done' LIMIT 1").fetchone() is not None
    if not has_samples and not has_profiles:
        raise RuntimeError("Chưa có ván nào phân tích xong")
    if out.exists():
        out.unlink()
    db = sqlite3.connect(out)
    db.executescript(BENCH_SCHEMA)
    n = _build_benchmarks(conn, cfg, db, log=log) if has_samples else 0
    if not has_samples:
        log("Chưa có ván mẫu phân tích xong: bảng benchmarks để trống")
    if has_profiles:
        build_profiles(conn, cfg, db, log=log)
    else:
        db.executescript(PROFILE_TABLE)
        log("Chưa thu thập ván cho hồ sơ khai cuộc (lệnh profiles): bảng opening_profiles để trống")
    db.execute("INSERT OR REPLACE INTO meta VALUES ('built_at', ?)", (utcnow(),))
    db.commit()
    db.close()
    return n


def _build_benchmarks(conn: sqlite3.Connection, cfg: AppConfig, db: sqlite3.Connection, *, log: Log) -> int:
    groups: dict[tuple[str, str], list[GameStats]] = {}
    info: dict[str, Any] = {"engine": set(), "depth": [], "source": set()}
    for r in conn.execute(
        "SELECT source, band, time_class, stats_white, stats_black, engine_version, depth FROM samples"
        " WHERE status = 'done'"
    ):
        groups.setdefault((r["band"], r["time_class"]), []).extend(
            [_stats(r["stats_white"]), _stats(r["stats_black"])]
        )
        info["engine"].add(r["engine_version"])
        info["depth"].append(r["depth"])
        info["source"].add(r["source"])
    if len(info["engine"]) != 1:
        raise RuntimeError(f"Ván mẫu được phân tích bằng nhiều bản Stockfish: {sorted(info['engine'])}")
    engine_version = next(iter(info["engine"]))
    shallow = sum(d < cfg.engine.metric_depth for d in info["depth"])
    if shallow:
        log(f"Cảnh báo: {shallow} ván dừng trước độ sâu {cfg.engine.metric_depth} do giới hạn thời gian")
    source = ",".join(sorted(info["source"]))
    rows = []
    for (band, time_class), stats in sorted(groups.items()):
        n_games = len(stats) // 2
        dist = bootstrap(
            stats,
            size=cfg.metrics.window_games,
            draws=cfg.metrics.bootstrap_draws,
            quantiles=(0.25, 0.5, 0.75),
        )
        for (metric, phase), (p25, med, p75) in sorted(dist.items()):
            rows.append(
                (source, band, time_class, metric, phase, p25, med, p75, n_games, engine_version,
                 cfg.engine.metric_depth, METRICS_VERSION)
            )  # fmt: skip
    db.executemany("INSERT INTO benchmarks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    db.executemany(
        "INSERT INTO meta VALUES (?, ?)",
        [("window_games", str(cfg.metrics.window_games)), ("source", source)],
    )
    log(f"Đã ghi {len(rows)} dòng mức chuẩn cho {len(groups)} nhóm (dải × thể thức)")
    return len(rows)
