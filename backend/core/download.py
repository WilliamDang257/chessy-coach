"""Tải file lớn theo luồng (nối lại bằng ``Range`` khi mất kết nối) và giải nén ``.zst`` theo luồng.

Dùng cho kho puzzle Lichess (app) và kho ván Lichess (``tools/benchmark_builder``).
"""

from __future__ import annotations

import codecs
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx

CHUNK = 1 << 20
RETRIES = 20

Progress = Callable[[int, int | None], None]  # (byte đã nhận, tổng byte nếu máy chủ báo)


def http_chunks(
    url: str,
    user_agent: str,
    *,
    client: httpx.Client | None = None,
    backoff_s: float = 5.0,
    on_progress: Progress | None = None,
    start: int = 0,
) -> Iterator[bytes]:
    """Tải theo luồng; mất kết nối giữa chừng thì nối lại từ byte đã nhận (``Range``), tối đa RETRIES lần.

    Bộ giải nén phía sau nhận các byte liền mạch nên không biết là đã nối lại. ``start``: bắt đầu từ byte
    này (tải tiếp file dở dang trên đĩa); byte đếm trong ``on_progress`` tính cả phần đã có.
    """
    own = client is None
    client = client or httpx.Client(timeout=60.0, follow_redirects=True)
    received = start
    total: int | None = None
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
                    if total is None:
                        if (crange := resp.headers.get("Content-Range")) and "/" in crange:
                            size = crange.rsplit("/", 1)[1]
                            total = int(size) if size.isdigit() else None
                        elif length := resp.headers.get("Content-Length"):
                            total = received + int(length)
                    for chunk in resp.iter_bytes(CHUNK):
                        received += len(chunk)
                        failures = 0
                        if on_progress is not None:
                            on_progress(received, total)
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


def download_file(
    url: str,
    dest: Path,
    user_agent: str,
    *,
    on_progress: Progress | None = None,
    cancelled: Callable[[], bool] | None = None,
    client: httpx.Client | None = None,
) -> Path:
    """Tải ``url`` về ``dest``; phần dở dang nằm ở ``dest.part`` và lần sau tải tiếp từ đó (``Range``).

    ``dest`` đã có thì không tải lại. ``cancelled()`` trả True thì dừng (giữ ``.part``, ném InterruptedError).
    """
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    start = part.stat().st_size if part.exists() else 0
    try:
        with part.open("ab") as fh:
            for chunk in http_chunks(url, user_agent, client=client, on_progress=on_progress, start=start):
                fh.write(chunk)
                if cancelled is not None and cancelled():
                    raise InterruptedError("Đã dừng tải")
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 416 and start:  # đã đủ byte từ lần trước
            pass
        else:
            raise
    part.replace(dest)
    return dest


def raw_chunks(source: str, user_agent: str, on_progress: Progress | None = None) -> Iterator[bytes]:
    """Byte của URL (``http(s)://``) hoặc file trên máy."""
    if source.startswith(("http://", "https://")):
        yield from http_chunks(source, user_agent, on_progress=on_progress)
        return
    path = Path(source)
    total = path.stat().st_size
    received = 0
    with path.open("rb") as fh:
        while chunk := fh.read(CHUNK):
            received += len(chunk)
            if on_progress is not None:
                on_progress(received, total)
            yield chunk


def text_chunks(source: str, user_agent: str, on_progress: Progress | None = None) -> Iterator[str]:
    """Văn bản UTF-8 theo từng khúc; ``.zst`` được giải nén theo luồng."""
    from compression.zstd import ZstdDecompressor

    zst = source.split("?")[0].endswith(".zst")
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    if not zst:
        for raw in raw_chunks(source, user_agent, on_progress):
            yield decoder.decode(raw)
        yield decoder.decode(b"", final=True)
        return
    # File của Lichess gồm nhiều frame zstd nối tiếp: hết một frame thì mở bộ giải nén mới cho phần còn lại.
    decomp = ZstdDecompressor()
    for raw in raw_chunks(source, user_agent, on_progress):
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


def iter_lines(chunks: Iterator[str]) -> Iterator[str]:
    """Tách khúc văn bản thành từng dòng (không kèm ký tự xuống dòng)."""
    buf = ""
    for chunk in chunks:
        buf += chunk
        lines = buf.split("\n")
        buf = lines.pop()
        yield from lines
    if buf:
        yield buf
