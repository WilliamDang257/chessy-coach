"""``python -m tools.study_builder verify|preview|approve [lesson_id ...]``.

- ``verify``: kiểm đáp án (Lichess Tablebase + Stockfish), bài đạt được ghi vào ``verified.json``.
- ``preview``: như verify nhưng xuất thêm trang HTML để người duyệt đọc.
- ``approve <id ...>``: ghi vào ``reviews.json`` rằng người dùng đã duyệt đúng nội dung này. Chỉ chạy sau khi
  người dùng đọc và đồng ý.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import httpx

from backend.core.config import APP_ROOT, get_config
from backend.db.database import utcnow
from backend.engine.stockfish import StockfishProcess
from backend.openings.book import OpeningBook
from backend.study.content import DEFAULT_DIR, REVIEWS, VERIFIED, content_hash, lesson_files, read_index
from backend.study.models import Lesson
from tools.study_builder.preview import render
from tools.study_builder.syzygy import LocalTablebase
from tools.study_builder.verify import Report, Verifier, open_cache, verified_entry

WORK_DIR = APP_ROOT / ".devdata"
SYZYGY_DIR = WORK_DIR / "syzygy"  # không có thư mục này thì hỏi Lichess cho mọi thế cờ
PARALLEL_LESSONS = 3


def _write_index(path: Path, data: dict[str, Any]) -> None:
    text = json.dumps(dict(sorted(data.items())), ensure_ascii=False, indent=2)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def _load(directory: Path) -> list[tuple[Lesson, dict[str, Any]]]:
    out = []
    for path in lesson_files(directory):
        raw = json.loads(path.read_text(encoding="utf-8"))
        lesson = Lesson.model_validate(raw)
        if lesson.id != path.stem or lesson.topic != path.parent.name:
            raise SystemExit(f"{path}: id/topic không khớp đường dẫn")
        out.append((lesson, raw))
    ids = [x.id for x, _ in out]
    if len(set(ids)) != len(ids):
        raise SystemExit("Trùng id bài học")
    return out


async def _verify(
    directory: Path, only: list[str], cache_path: Path
) -> list[tuple[Lesson, dict[str, Any], Report]]:
    cfg = get_config()
    everything = _load(directory)
    chosen = [x for x in everything if not only or x[0].id in only]
    cache = open_cache(cache_path)
    engine = StockfishProcess(
        cfg.engine.resolved_path(),
        threads=cfg.engine.threads_live,
        hash_mb=cfg.engine.hash_mb,
        timeout_s=cfg.engine.request_timeout_s,
        name="study",
    )
    verified = read_index(directory / VERIFIED)
    out = []
    async with httpx.AsyncClient() as http:
        verifier = Verifier(
            cfg,
            LocalTablebase(cache, http, cfg.tablebase, SYZYGY_DIR),
            engine,
            OpeningBook.from_files(),
            cache,
        )
        try:
            # Vài bài một lúc: chờ mạng (tablebase) xen với engine, không dồn quá nhiều lời gọi tới Lichess.
            slots = asyncio.Semaphore(PARALLEL_LESSONS)
            known = {x.id for x, _ in everything}

            async def check(lesson: Lesson) -> Report:
                async with slots:
                    return await verifier.lesson(lesson, known)

            reports = await asyncio.gather(*(check(x) for x, _ in chosen))
            for (lesson, raw), report in zip(chosen, reports, strict=True):
                verified.pop(lesson.id, None)
                if not report.errors:
                    digest = content_hash(raw)
                    verified[lesson.id] = verified_entry(digest, report, cfg, engine.version or None)
                out.append((lesson, raw, report))
        finally:
            await engine.stop()
            cache.close()
    _write_index(
        directory / VERIFIED, {k: v for k, v in verified.items() if k in {x.id for x, _ in everything}}
    )
    return out


def _approve(directory: Path, ids: list[str]) -> int:
    if not ids:
        raise SystemExit("approve cần ghi rõ id từng bài đã duyệt")
    verified, reviews = read_index(directory / VERIFIED), read_index(directory / REVIEWS)
    lessons = {x.id: raw for x, raw in _load(directory)}
    for lid in ids:
        if lid not in lessons:
            raise SystemExit(f"Không có bài {lid}")
        digest = content_hash(lessons[lid])
        if verified.get(lid, {}).get("hash") != digest:
            raise SystemExit(f"{lid}: nội dung chưa qua verify, chạy verify trước")
        reviews[lid] = {"hash": digest, "approved_at": utcnow()}
    _write_index(directory / REVIEWS, reviews)
    print("Đã duyệt:", ", ".join(ids))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tools.study_builder")
    parser.add_argument("command", choices=["verify", "preview", "approve"])
    parser.add_argument("lessons", nargs="*")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--cache", type=Path, default=WORK_DIR / "study_cache.sqlite")
    parser.add_argument("--out", type=Path, default=WORK_DIR / "study_preview.html")
    args = parser.parse_args(argv)
    if args.command == "approve":
        return _approve(args.dir, args.lessons)
    results = asyncio.run(_verify(args.dir, args.lessons, args.cache))
    for lesson, _, report in results:
        print(f"{'LỖI' if report.errors else 'ĐẠT'} {lesson.id} ({len(lesson.exercises)} bài tập)")
        for x in report.errors:
            print("  lỗi:", x)
        for x in report.warnings:
            print("  chú ý:", x)
    if args.command == "preview":
        reviews = read_index(args.dir / REVIEWS)
        pages = [
            (les, rep, "đã duyệt" if reviews.get(les.id, {}).get("hash") == content_hash(raw) else "nháp")
            for les, raw, rep in results
        ]
        args.out.write_text(render(pages), encoding="utf-8")
        print("Xem trước:", args.out)
    return 1 if any(r.errors for _, _, r in results) else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
