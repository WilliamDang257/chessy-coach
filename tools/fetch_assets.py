"""Tải các binary lớn không nằm trong git (Stockfish) cho hệ điều hành đang chạy.

Chạy: ``python -m tools.fetch_assets``. Windows: ``assets/stockfish/stockfish.exe``;
macOS: ``assets/stockfish/stockfish`` (bản universal, chạy cả Apple Silicon lẫn Intel).
"""

from __future__ import annotations

import io
import sys
import tarfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
STOCKFISH_VERSION = "sf_19"
_RELEASES = f"https://github.com/official-stockfish/Stockfish/releases/download/{STOCKFISH_VERSION}/"
LICENSE_MEMBER = "stockfish/Copying.txt"


@dataclass(frozen=True)
class StockfishBuild:
    archive: str  # tên file trên GitHub Releases của Stockfish
    member: str  # file chạy bên trong archive
    target: str  # tên lưu trong assets/stockfish


BUILDS = {
    "win32": StockfishBuild(
        "stockfish-windows-x86-64-universal.zip",
        "stockfish/stockfish-windows-x86-64-universal.exe",
        "stockfish.exe",
    ),
    "darwin": StockfishBuild(
        "stockfish-macos-universal.tar.gz", "stockfish/stockfish-macos-universal", "stockfish"
    ),
}


def _extract(data: bytes, archive: str, members: list[str]) -> list[bytes]:
    if archive.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            return [zf.read(m) for m in members]
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
        out = []
        for m in members:
            fh = tf.extractfile(m)
            if fh is None:
                raise FileNotFoundError(m)
            out.append(fh.read())
        return out


def fetch_stockfish(dest_dir: Path, platform: str = sys.platform) -> Path:
    build = BUILDS.get(platform)
    if build is None:
        raise SystemExit(f"Chưa hỗ trợ tải Stockfish cho {platform}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / build.target
    if target.is_file():
        print(f"Đã có {target}")
        return target
    url = _RELEASES + build.archive
    print(f"Đang tải {url} ...")
    resp = httpx.get(url, follow_redirects=True, timeout=300)
    resp.raise_for_status()
    binary, license_text = _extract(resp.content, build.archive, [build.member, LICENSE_MEMBER])
    target.write_bytes(binary)
    target.chmod(0o755)
    (dest_dir / "Copying.txt").write_bytes(license_text)
    print(f"Đã lưu {target}")
    return target


def main() -> int:
    fetch_stockfish(ROOT / "assets" / "stockfish")
    return 0


if __name__ == "__main__":
    sys.exit(main())
