"""Tải các binary lớn không nằm trong git (Stockfish).

Chạy: ``python -m tools.fetch_assets``
"""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
STOCKFISH_VERSION = "sf_19"
STOCKFISH_URL = (
    "https://github.com/official-stockfish/Stockfish/releases/download/"
    f"{STOCKFISH_VERSION}/stockfish-windows-x86-64-universal.zip"
)
STOCKFISH_MEMBER = "stockfish/stockfish-windows-x86-64-universal.exe"
LICENSE_MEMBER = "stockfish/Copying.txt"


def fetch_stockfish(dest_dir: Path) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / "stockfish.exe"
    if target.is_file():
        print(f"Đã có {target}")
        return target
    print(f"Đang tải {STOCKFISH_URL} ...")
    resp = httpx.get(STOCKFISH_URL, follow_redirects=True, timeout=300)
    resp.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        target.write_bytes(zf.read(STOCKFISH_MEMBER))
        (dest_dir / "Copying.txt").write_bytes(zf.read(LICENSE_MEMBER))
    print(f"Đã lưu {target}")
    return target


def main() -> int:
    fetch_stockfish(ROOT / "assets" / "stockfish")
    return 0


if __name__ == "__main__":
    sys.exit(main())
