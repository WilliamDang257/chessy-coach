"""Benchmark builder (chạy phía nhà phát triển): dựng ``assets/benchmarks.sqlite`` từ kho ván Lichess.

  python -m tools.benchmark_builder sample  --source https://database.lichess.org/standard/lichess_db_standard_rated_2025-01.pgn.zst
  python -m tools.benchmark_builder analyse --workers 3 --threads 2   # Ctrl+C để dừng, chạy lại để tiếp
  python -m tools.benchmark_builder analyse --time-classes rapid --per-band 100   # bản nhỏ trước
  python -m tools.benchmark_builder status
  python -m tools.benchmark_builder build

Xem docs/Chess_coach_app_description.md, mục "Mức chuẩn theo Elo".
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

from backend.core.config import APP_ROOT, get_config
from tools.benchmark_builder.work import analyse_samples, build, open_work, sample

DEFAULT_WORK = APP_ROOT / ".devdata" / "benchmark_work.sqlite"
DEFAULT_OUT = APP_ROOT / "assets" / "benchmarks.sqlite"


def log(msg: str) -> None:
    print(msg, flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.benchmark_builder")
    parser.add_argument("--work", type=Path, default=DEFAULT_WORK, help="file làm việc (chạy tiếp được)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("sample", help="lấy ván mẫu từ kho Lichess")
    sp.add_argument("--source", required=True, help="URL hoặc file .pgn.zst / .pgn")
    sp.add_argument("--time-classes", default="rapid,classical")
    sp.add_argument("--max-games", type=int, default=20_000_000, help="dừng sau khi xem chừng này ván")
    ap = sub.add_parser("analyse", help="phân tích ván mẫu (chạy tiếp từ chỗ dừng)")
    cpus = os.cpu_count() or 4
    ap.add_argument(
        "--workers", type=int, default=max(1, (cpus - 2) // 2), help="số Stockfish chạy song song"
    )
    ap.add_argument("--threads", type=int, default=2, help="số luồng mỗi Stockfish")
    ap.add_argument("--limit", type=int, default=None, help="chỉ phân tích chừng này ván rồi dừng")
    ap.add_argument("--time-classes", default=None, help="vd. rapid hoặc rapid,classical (mặc định: tất cả)")
    ap.add_argument("--per-band", type=int, default=None, help="tối đa chừng này ván đã xong mỗi dải")
    sub.add_parser("status", help="số ván mẫu theo dải và trạng thái")
    bp = sub.add_parser("build", help="ghi benchmarks.sqlite")
    bp.add_argument("--out", type=Path, default=DEFAULT_OUT)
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
        )
        log(f"Đã lấy thêm {added} ván mẫu.")
    elif args.cmd == "analyse":
        try:
            asyncio.run(
                analyse_samples(
                    conn,
                    cfg,
                    workers=args.workers,
                    threads=args.threads,
                    limit=args.limit,
                    log=log,
                    time_classes=args.time_classes.split(",") if args.time_classes else None,
                    per_band=args.per_band,
                )
            )
        except KeyboardInterrupt:
            log("Đã dừng; chạy lại lệnh analyse để tiếp tục.")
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
