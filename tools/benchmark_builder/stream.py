"""Đọc dần kho ván Lichess (``.pgn.zst`` qua URL hoặc file, hoặc ``.pgn``) và lọc ván mẫu.

Không tải cả file (một tháng gần đây khoảng 30 GB nén): giải nén theo luồng và dừng khi đủ mẫu.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from backend.core.config import AppConfig
from backend.core.download import http_chunks, raw_chunks
from backend.core.download import text_chunks as text_chunks  # dùng lại trong work.py, profiles.py
from backend.goals.gap import BENCHMARK_TIME_CLASSES
from backend.goals.metrics import time_class_from_control

_HEADER = re.compile(r'^\[(\w+) "(.*)"\]$', re.MULTILINE)
SAMPLED_TIME_CLASSES = BENCHMARK_TIME_CLASSES


# Tải và giải nén theo luồng dùng chung với app (backend/core/download.py).
_http_chunks = http_chunks
_raw_chunks = raw_chunks


def iter_games(chunks: Iterator[str]) -> Iterator[str]:
    """Tách văn bản thành từng ván. Mỗi ván bắt đầu bằng ``[Event`` sau một dòng trống."""
    sep = "\n\n[Event "
    buf = ""
    for chunk in chunks:
        buf += chunk
        parts = buf.split(sep)
        buf = parts.pop()  # phần cuối có thể chưa trọn ván
        for k, part in enumerate(parts):
            text = part if k == 0 else "[Event " + part
            if text.strip():
                yield text.strip()
        if parts:
            buf = "[Event " + buf
    if buf.strip():
        yield buf.strip()


def headers_of(game_text: str) -> dict[str, str]:
    head = game_text.split("\n\n", 1)[0]
    return dict(_HEADER.findall(head))


@dataclass(frozen=True)
class Candidate:
    site: str
    band: str
    time_class: str
    white_elo: int
    black_elo: int
    pgn: str


def band_of(elo: int, cfg: AppConfig) -> str | None:
    b = cfg.benchmark
    if elo < b.band_min or elo >= b.band_max:
        return None
    low = b.band_min + (elo - b.band_min) // b.band_width * b.band_width
    return f"{low}-{low + b.band_width}"


def accept(game_text: str, cfg: AppConfig) -> Candidate | None:
    """Ván rated cờ tiêu chuẩn, blitz/rapid/classical, kết thúc bình thường hoặc hết giờ, không phải bot,
    cả hai người cùng dải Elo, đủ số nước tối thiểu."""
    h = headers_of(game_text)
    if not h.get("Event", "").startswith("Rated") or h.get("Variant", "Standard") != "Standard":
        return None
    if h.get("Termination") not in {"Normal", "Time forfeit"} or "BOT" in (
        h.get("WhiteTitle"),
        h.get("BlackTitle"),
    ):
        return None
    if h.get("Result") not in {"1-0", "0-1", "1/2-1/2"}:
        return None
    time_class = time_class_from_control(h.get("TimeControl"), cfg.time_class)
    if time_class not in SAMPLED_TIME_CLASSES:
        return None
    try:
        white, black = int(h["WhiteElo"]), int(h["BlackElo"])
    except KeyError, ValueError:
        return None
    band = band_of(white, cfg)
    if band is None or band != band_of(black, cfg):
        return None
    moves_text = game_text.split("\n\n", 1)[1] if "\n\n" in game_text else ""
    if f" {cfg.metrics.min_moves_for_metrics}. " not in f" {moves_text}":
        return None  # chưa tới nước tối thiểu
    if "%clk" not in moves_text:
        return None  # cần đồng hồ cho chỉ số thời gian
    return Candidate(h.get("Site", ""), band, time_class, white, black, game_text.strip() + "\n")
