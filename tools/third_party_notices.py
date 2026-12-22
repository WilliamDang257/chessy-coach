"""Gom giấy phép của các thành phần đi kèm bản đóng gói vào một file văn bản.

Gồm: Python runtime, các gói Python mà ``chesscoach`` cần lúc chạy (đệ quy theo metadata, bỏ gói dev),
các gói npm của giao diện (``dependencies`` của frontend, đệ quy, bỏ devDependencies), Stockfish.
Giấy phép MIT/BSD yêu cầu kèm văn bản giấy phép trong mọi bản phân phối; bundle JS sau khi build đã
bỏ hết chú thích nên phải gom riêng.

Chạy: ``python -m tools.third_party_notices <file ra>`` (packaging/build.ps1 gọi sau ``npm run build``).
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LICENSE_NAMES = re.compile(r"^(licen[cs]e|copying|notice)([.\-_].*)?$", re.IGNORECASE)
SEP = "=" * 78


def _req_name(req: str) -> str | None:
    """Tên gói từ một dòng Requires-Dist; bỏ phụ thuộc chỉ dùng cho extra (dev, tùy chọn)."""
    if "extra ==" in req:
        return None
    m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._\-]*)", req)
    return m[1] if m else None


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def python_distributions() -> list[metadata.Distribution]:
    # Đọc thẳng pyproject.toml: metadata cài đặt (egg-info) có thể cũ hơn danh sách phụ thuộc.
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    seen: dict[str, metadata.Distribution] = {}
    todo = [_req_name(r) for r in project["dependencies"]]
    while todo:
        name = todo.pop()
        if not name or _norm(name) in seen:
            continue
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue  # phụ thuộc theo nền tảng không cài trên máy build (không đóng gói)
        seen[_norm(name)] = dist
        todo.extend(_req_name(r) for r in dist.requires or [])
    return sorted(seen.values(), key=lambda d: _norm(d.metadata["Name"]))


def _python_license_texts(dist: metadata.Distribution) -> list[str]:
    texts = []
    for f in dist.files or []:
        if LICENSE_NAMES.match(f.name) and ".dist-info" in str(f.parent):
            try:
                texts.append(Path(str(dist.locate_file(f))).read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
    return texts


def _license_label(dist: metadata.Distribution) -> str:
    md = dist.metadata
    expr = md.get("License-Expression")
    if expr:
        return expr
    classifiers = [
        c.split("::")[-1].strip() for c in md.get_all("Classifier") or [] if c.startswith("License ::")
    ]
    if classifiers:
        return ", ".join(classifiers)
    lic = (md.get("License") or "").strip()
    return lic.splitlines()[0][:80] if lic else "xem văn bản dưới"


def python_section() -> list[str]:
    out = []
    runtime_license = Path(sys.base_prefix) / "LICENSE.txt"
    if runtime_license.is_file():
        header = f"Python {sys.version.split()[0]} — PSF-2.0"
        out += [SEP, header, SEP, runtime_license.read_text(encoding="utf-8")]
    for dist in python_distributions():
        name, version = dist.metadata["Name"], dist.version
        texts = _python_license_texts(dist)
        body = "\n\n".join(texts) if texts else "(gói không kèm file giấy phép; xem trang dự án)"
        url = dist.metadata.get("Home-page") or next(
            (u.split(",", 1)[-1].strip() for u in dist.metadata.get_all("Project-URL") or []), ""
        )
        out += [SEP, f"{name} {version} — {_license_label(dist)}" + (f"\n{url}" if url else ""), SEP, body]
    return out


def npm_packages(frontend: Path) -> list[Path]:
    """Thư mục các gói npm lúc chạy (dependencies, đệ quy), tìm theo cách Node phân giải node_modules."""
    nm = frontend / "node_modules"
    seen: dict[str, Path] = {}

    def resolve(name: str, start: Path) -> Path | None:
        for base in [start, *start.parents]:
            cand = base / "node_modules" / name
            if (cand / "package.json").is_file():
                return cand
            if base == frontend:
                break
        cand = nm / name
        return cand if (cand / "package.json").is_file() else None

    def visit(pkg_dir: Path, deps: dict[str, str]) -> None:
        for name in deps:
            found = resolve(name, pkg_dir)
            if found is None or str(found) in seen:
                continue
            seen[str(found)] = found
            data = json.loads((found / "package.json").read_text(encoding="utf-8"))
            visit(found, {**data.get("dependencies", {}), **data.get("peerDependencies", {})})

    root = json.loads((frontend / "package.json").read_text(encoding="utf-8"))
    visit(frontend, root.get("dependencies", {}))
    return sorted(seen.values(), key=lambda p: p.name)


def npm_section(frontend: Path) -> list[str]:
    out = []
    for pkg in npm_packages(frontend):
        data = json.loads((pkg / "package.json").read_text(encoding="utf-8"))
        files = sorted(f for f in pkg.iterdir() if f.is_file() and LICENSE_NAMES.match(f.name))
        body = "\n\n".join(f.read_text(encoding="utf-8", errors="replace") for f in files)
        license_field = data.get("license")
        label = license_field if isinstance(license_field, str) else "xem văn bản dưới"
        out += [SEP, f"{data['name']} {data.get('version', '')} (npm) — {label}", SEP,
                body or "(gói không kèm file giấy phép; xem trang dự án)"]
    return out


def build(out: Path) -> None:
    parts = [
        "ChessCoach — giấy phép thành phần bên thứ ba / Third-party notices",
        "ChessCoach: GPL-3.0-or-later, https://github.com/WilliamDang257/chessy-coach",
        "Stockfish: GPL-3.0, https://github.com/official-stockfish/Stockfish"
        " (văn bản: LICENSES/stockfish-GPL-3.0.txt)",
        "Dữ liệu Lichess (chess-openings, Open Database, puzzle): CC0-1.0",
        "",
        *python_section(),
        *npm_section(ROOT / "frontend"),
    ]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(parts) + "\n", encoding="utf-8")


def main(argv: list[str]) -> int:
    out = Path(argv[1]) if len(argv) > 1 else ROOT / "backend" / "ui" / "THIRD_PARTY_NOTICES.txt"
    build(out)
    print(f"Đã ghi {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
