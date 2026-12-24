"""Tạo ``packaging/chesscoach.ico`` (Windows) và ``chesscoach.icns`` (macOS): bàn cờ 4x4 với chấm xanh
"nước tốt nhất" — không cần thư viện ảnh.

Chạy lại khi muốn đổi biểu tượng: ``python -m tools.make_icon``.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

LIGHT = (240, 217, 181, 255)
DARK = (181, 136, 99, 255)
DOT = (26, 127, 55, 255)
CLEAR = (0, 0, 0, 0)
SIZES = (16, 24, 32, 48, 64, 128, 256)
OUT = Path(__file__).resolve().parents[1] / "packaging" / "chesscoach.ico"
OUT_ICNS = OUT.with_suffix(".icns")
# Mã loại ICNS chứa PNG: (mã, cạnh ảnh) theo Apple; macOS 10.7+ đọc được.
ICNS_TYPES = (
    (b"icp4", 16),
    (b"icp5", 32),
    (b"icp6", 64),
    (b"ic07", 128),
    (b"ic08", 256),
    (b"ic09", 512),
    (b"ic10", 1024),
    (b"ic11", 32),
    (b"ic12", 64),
    (b"ic13", 256),
    (b"ic14", 512),
)


def _pixel(x: float, y: float) -> tuple[int, int, int, int]:
    """Màu tại tọa độ chuẩn hóa 0..1."""
    r = 0.12  # bo góc
    cx, cy = min(max(x, r), 1 - r), min(max(y, r), 1 - r)
    if (x - cx) ** 2 + (y - cy) ** 2 > r * r:
        return CLEAR
    if (x - 0.625) ** 2 + (y - 0.375) ** 2 < 0.085**2:  # chấm trên ô (2, 1)
        return DOT
    return LIGHT if (int(x * 4) + int(y * 4)) % 2 == 0 else DARK


def _png(size: int) -> bytes:
    rows = bytearray()
    for j in range(size):
        rows.append(0)
        for i in range(size):
            rows.extend(_pixel((i + 0.5) / size, (j + 0.5) / size))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(rows), 9))
        + chunk(b"IEND", b"")
    )


def build() -> bytes:
    images = [_png(s) for s in SIZES]
    out = bytearray(struct.pack("<HHH", 0, 1, len(images)))
    offset = 6 + 16 * len(images)
    for size, data in zip(SIZES, images, strict=True):
        dim = 0 if size >= 256 else size
        out += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    for data in images:
        out += data
    return bytes(out)


def build_icns() -> bytes:
    cache: dict[int, bytes] = {}
    body = bytearray()
    for kind, size in ICNS_TYPES:
        data = cache.setdefault(size, _png(size))
        body += kind + struct.pack(">I", 8 + len(data)) + data
    return b"icns" + struct.pack(">I", 8 + len(body)) + bytes(body)


if __name__ == "__main__":
    OUT.write_bytes(build())
    OUT_ICNS.write_bytes(build_icns())
    print(OUT, OUT_ICNS)
