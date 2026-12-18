"""Đọc dần kho ván Lichess (``.pgn.zst`` qua URL hoặc file, hoặc ``.pgn``) và lọc ván mẫu.

Không tải cả file (một tháng gần đây khoảng 30 GB nén): giải nén theo luồng và dừng khi đủ mẫu.
"""

from __future__ import annotations

import codecs
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import httpx

from backend.core.config import AppConfig
from backend.goals.metrics import time_class_from_control

CHUNK = 1 << 20
_HEADER = re.compile(r'^\[(\w+) "(.*)"\]$', re.MULTILINE)
SAMPLED_TIME_CLASSES = ("rapid", "classical")


RETRIES = 20


def _http_chunks(
    url: str, user_agent: str, *, client: httpx.Client | None = None, backoff_s: float = 5.0
) -> Iterator[bytes]:
    """Tải theo luồng; mất kết nối giữa chừng thì nối lại từ byte đã nhận (``Range``), tối đa RETRIES lần.

    Bộ giải nén phía sau nhận các byte liền mạch nên không biết là đã nối lại.
    """
    own = client is None
    client = client or httpx.Client(timeout=60.0, follow_redirects=True)
    received = 0
    failures = 0
    try:
        while True:
            headers = {"User-Agent": user_agent}
            if received:
                headers["Range"] = f"bytes={received}-"
            try:
                with client.stream("GET", url, headers=headers) as resp:
                    resp.raise_for_status()
                    if received and resp.status_code != 206:
                        raise RuntimeError("Máy chủ không hỗ trợ tải tiếp (Range); chạy lại từ đầu")
                    for chunk in resp.iter_bytes(CHUNK):
                        received += len(chunk)
                        failures = 0
                        yield chunk
                return
            except httpx.TransportError:
                failures += 1
                if failures > RETRIES:
                    raise
                time.sleep(backoff_s * failures)
    finally:
        if own:
            client.close()


def _raw_chunks(source: str, user_agent: str) -> Iterator[bytes]:
    if source.startswith(("http://", "https://")):
        yield from _http_chunks(source, user_agent)
    else:
        with Path(source).open("rb") as fh:
            while chunk := fh.read(CHUNK):
                yield chunk


def text_chunks(source: str, user_agent: str) -> Iterator[str]:
    """Văn bản PGN theo từng khúc; ``.zst`` được giải nén theo luồng."""
    from compression.zstd import ZstdDecompressor

    zst = source.split("?")[0].endswith(".zst")
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    if not zst:
        for raw in _raw_chunks(source, user_agent):
            yield decoder.decode(raw)
        yield decoder.decode(b"", final=True)
        return
    # File của Lichess gồm nhiều frame zstd nối tiếp: hết một frame thì mở bộ giải nén mới cho phần còn lại.
    decomp = ZstdDecompressor()
    for raw in _raw_chunks(source, user_agent):
        data = raw
        while data:
            out = decomp.decompress(data)
            if out:
                yield decoder.decode(out)
            if decomp.eof:
                data = decomp.unused_data
                decomp = ZstdDecompressor()
            else:
                data = b""
    yield decoder.decode(b"", final=True)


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
    """Ván rated cờ tiêu chuẩn, rapid/classical, kết thúc bình thường hoặc hết giờ, không phải bot,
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
