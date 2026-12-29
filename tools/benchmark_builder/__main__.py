"""Benchmark builder (chạy phía nhà phát triển): dựng ``assets/benchmarks.sqlite`` từ kho ván Lichess.

  python -m tools.benchmark_builder sample  --source https://database.lichess.org/standard/lichess_db_standard_rated_2025-01.pgn.zst
  python -m tools.benchmark_builder analyse --workers 3 --threads 2   # Ctrl+C để dừng, chạy lại để tiếp
  python -m tools.benchmark_builder analyse --time-classes rapid --per-band 100   # bản nhỏ trước
  python -m tools.benchmark_builder sample  --source <URL> --time-classes blitz   # chỉ thêm blitz (từ 1500)
  python -m tools.benchmark_builder profiles --source <URL kho Lichess>   # hồ sơ khai cuộc, không cần engine
  python -m tools.benchmark_builder status
  python -m tools.benchmark_builder build

Xem docs/Chess_coach_app_description.md, mục "Mức chuẩn theo Elo".
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sqlite3
import sys
from pathlib import Path

from backend.core.config import APP_ROOT, AppConfig, get_config
from backend.engine.stockfish import StockfishProcess
from tools.benchmark_builder.profiles import collect, evaluate_mainlines
from tools.benchmark_builder.progress import ProgressWriter, default_data_dirs
from tools.benchmark_builder.publish import Publisher, publish
from tools.benchmark_builder.work import analyse_samples, build, open_work, sample

DEFAULT_WORK = APP_ROOT / ".devdata" / "benchmark_work.sqlite"
DEFAULT_OUT = APP_ROOT / "assets" / "benchmarks.sqlite"


def elo_range(text: str) -> tuple[int, int]:
    low, _, high = text.partition("-")
    return int(low), int(high)


def log(msg: str) -> None:
    print(msg, flush=True)


async def _evaluate(conn: sqlite3.Connection, cfg: AppConfig) -> None:
    engine = StockfishProcess(
        cfg.engine.resolved_path(),
        threads=2,
        hash_mb=cfg.engine.hash_mb,
        timeout_s=cfg.engine.request_timeout_s,
        name="profile",
    )
    await engine.start()
    try:
        await evaluate_mainlines(conn, cfg, engine, log=log)
    finally:
        await engine.stop()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.benchmark_builder")
    parser.add_argument("--work", type=Path, default=DEFAULT_WORK, help="file làm việc (chạy tiếp được)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("sample", help="lấy ván mẫu từ kho Lichess")
    sp.add_argument("--source", required=True, help="URL hoặc file .pgn.zst / .pgn")
    sp.add_argument("--time-classes", default="blitz,rapid,classical")
    sp.add_argument("--max-games", type=int, default=20_000_000, help="dừng sau khi xem chừng này ván")
    sp.add_argument("--per-band", type=int, default=None, help="số ván mỗi dải (mặc định: games_per_band)")
    sp.add_argument("--elo", type=elo_range, default=None, help="chỉ lấy các dải trong khoảng, vd. 1800-2100")
    ap = sub.add_parser("analyse", help="phân tích ván mẫu (chạy tiếp từ chỗ dừng)")
    cpus = os.cpu_count() or 4
    ap.add_argument(
        "--workers", type=int, default=max(1, (cpus - 2) // 2), help="số Stockfish chạy song song"
    )
    ap.add_argument("--threads", type=int, default=2, help="số luồng mỗi Stockfish")
    ap.add_argument("--limit", type=int, default=None, help="chỉ phân tích chừng này ván rồi dừng")
    ap.add_argument("--time-classes", default=None, help="vd. rapid hoặc rapid,classical (mặc định: tất cả)")
    ap.add_argument("--per-band", type=int, default=None, help="tối đa chừng này ván đã xong mỗi dải")
    ap.add_argument("--high-first", action="store_true", help="làm hết dải Elo cao trước rồi mới xuống thấp")
    ap.add_argument(
        "--elo-first", type=elo_range, default=None, help="làm khoảng Elo này trước rồi lan ra, vd. 1800-2100"
    )
    pp = sub.add_parser("profiles", help="thu thập ván cho hồ sơ khai cuộc, rồi chấm biến chính")
    pp.add_argument("--source", default=None, help="URL hoặc file .pgn.zst / .pgn (bỏ trống: chỉ chấm)")
    pp.add_argument("--time-classes", default="rapid,classical")
    pp.add_argument("--max-games", type=int, default=20_000_000, help="dừng sau khi xem chừng này ván")
    pp.add_argument("--no-eval", action="store_true", help="không chấm biến chính bằng Stockfish")
    sub.add_parser("status", help="số ván mẫu theo dải và trạng thái")
    bp = sub.add_parser("build", help="ghi benchmarks.sqlite")
    bp.add_argument("--out", type=Path, default=DEFAULT_OUT)
    bp.add_argument("--no-publish", action="store_true", help="không chép bảng vào thư mục dữ liệu của app")
    args = parser.parse_args(argv)

    cfg = get_config()
    conn = open_work(args.work)
    if args.cmd == "sample":
        added = sample(
            conn,
            cfg,
            source=args.source,
            time_classes=args.time_classes.split(","),
            max_games=args.max_games,
            log=log,
            per_band=args.per_band,
            elo=args.elo,
        )
        log(f"Đã lấy thêm {added} ván mẫu.")
    elif args.cmd == "analyse":
        time_classes = args.time_classes.split(",") if args.time_classes else None
        writer = ProgressWriter(conn, time_classes, args.per_band, args.workers)
        publisher = Publisher(args.work, cfg, default_data_dirs(), every=cfg.benchmark.publish_every, log=log)
        last = [0, 0]

        def progress(done: int, total: int) -> None:
            last[:] = [done, total]
            writer.write("running", done, total)
            publisher.maybe(done)

        state = "failed"
        try:
            asyncio.run(
                analyse_samples(
                    conn,
                    cfg,
                    workers=args.workers,
                    threads=args.threads,
                    limit=args.limit,
                    log=log,
                    time_classes=time_classes,
                    per_band=args.per_band,
                    on_progress=progress,
                    high_first=args.high_first,
                    elo_first=args.elo_first,
                )
            )
            state = "finished"
        except KeyboardInterrupt:
            state = "stopped"
            log("Đã dừng; chạy lại lệnh analyse để tiếp tục.")
        finally:
            writer.write(state, *last)
            if last[0]:
                publisher.final()
    elif args.cmd == "profiles":
        if args.source:
            try:
                collect(conn, cfg, source=args.source, time_classes=args.time_classes.split(","),
                        max_games=args.max_games, log=log)  # fmt: skip
            except KeyboardInterrupt:
                log("Đã dừng; ván đã lưu được giữ lại.")
        if not args.no_eval:
            asyncio.run(_evaluate(conn, cfg))
    elif args.cmd == "status":
        rows = conn.execute(
            "SELECT time_class, band, SUM(status = 'done') AS done, SUM(status = 'pending') AS pending,"
            " SUM(status = 'failed') AS failed, AVG(seconds) AS secs FROM samples GROUP BY 1, 2 ORDER BY 1, 2"
        ).fetchall()
        for r in rows:
            secs = f"{r['secs']:.0f} s/ván" if r["secs"] else ""
            counts = f"xong {r['done']:>4}  chờ {r['pending']:>4}  lỗi {r['failed']:>3}"
            print(f"{r['time_class']:<10}{r['band']:<11}{counts}  {secs}")
        if not rows:
            print("Chưa có ván mẫu nào.")
    elif args.cmd == "build":
        try:
            build(conn, cfg, args.out, log=log)
        except RuntimeError as exc:
            print(exc, file=sys.stderr)
            return 1
        if not args.no_publish:
            n = publish(args.work, cfg, default_data_dirs(), log=log)
            log(f"Đã xuất bảng cho app vào {n} thư mục dữ liệu (trang Mức chuẩn).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
