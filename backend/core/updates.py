"""Kiểm tra và cài bản cập nhật từ GitHub Releases.

Bản phát hành mới nhất (không tính pre-release) phải có tag dạng ``v1.2.3`` và asset của hệ điều hành
đang chạy: Windows ``<updates.asset_prefix><phiên bản>.exe`` (trình cài Inno Setup), macOS
``<updates.macos_asset_prefix><phiên bản>.dmg`` (chỉ báo có bản mới kèm link tải).
Cài đặt (Windows): tải asset vào ``<data_dir>/updates``, kiểm SHA-256 nếu GitHub cung cấp, chạy trình
cài ở chế độ im lặng rồi báo cửa sổ app tự đóng (``EXIT_FOR_UPDATE``) để trình cài thay file;
trình cài mở lại app khi xong. Lần mở sau, app xem trình cài còn lại trong ``updates`` để báo kết quả
(``take_last_update``).
"""

from __future__ import annotations

import hashlib
import logging
import re
import subprocess
import sys
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx

from backend.core.config import UpdatesConfig
from backend.core.errors import AppError

log = logging.getLogger(__name__)

_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
# /VERYSILENT: không hiện cửa sổ nào (/SILENT vẫn hiện cửa sổ tiến trình của trình cài).
INSTALLER_ARGS = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"]

# Cửa sổ desktop chờ sự kiện này để tự đóng (xem backend/desktop.py).
EXIT_FOR_UPDATE = threading.Event()


def parse_version(text: str) -> tuple[int, int, int] | None:
    m = _VERSION_RE.match(text.strip())
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


@dataclass(frozen=True)
class UpdateInfo:
    current: str
    latest: str | None = None
    available: bool = False
    page_url: str | None = None
    notes: str | None = None
    asset_name: str | None = None
    asset_url: str | None = None
    sha256: str | None = None
    error: str | None = None

    def public(self) -> dict[str, Any]:
        """Phần trả cho giao diện (không cần URL tải trực tiếp)."""
        data = asdict(self)
        data.pop("asset_url")
        data.pop("sha256")
        return data


@dataclass
class DownloadProgress:
    """Tiến độ tải trình cài, giao diện hỏi định kỳ (``total`` = None khi chưa biết kích thước)."""

    downloaded: int = 0
    total: int | None = None


@dataclass(frozen=True)
class LastUpdate:
    version: str
    ok: bool


def take_last_update(updates_dir: Path, cfg: UpdatesConfig, current: str) -> LastUpdate | None:
    """Kết quả lần cập nhật vừa rồi, suy từ trình cài đã tải; dọn file để chỉ báo một lần.

    Trình cài đúng phiên bản đang chạy: cập nhật thành công. Trình cài mới hơn: lần cài đó không xong.
    """
    now = parse_version(current)
    result: LastUpdate | None = None
    for path in sorted(updates_dir.glob(f"{cfg.asset_prefix}*.exe")):
        version = path.stem.removeprefix(cfg.asset_prefix)
        parsed = parse_version(version)
        if parsed is None or now is None:
            continue
        ok = parsed == now
        try:
            if ok:
                # Trình cài có thể chưa thoát hẳn: Windows không cho xoá exe đang chạy nhưng cho đổi tên.
                path = path.replace(path.with_suffix(".done"))
            path.unlink()
        except OSError:
            if not ok:  # đang bị khoá: trình cài còn chạy, chưa phải lỗi
                continue
        if ok or (parsed > now and result is None):
            result = LastUpdate(version, ok)
    return result


def _download_prefix(cfg: UpdatesConfig) -> str:
    return f"https://github.com/{cfg.repo}/releases/download/"


def asset_name(cfg: UpdatesConfig, version: str, platform: str = sys.platform) -> str:
    """Tên asset của bản phát hành cho hệ điều hành ``platform``."""
    if platform == "darwin":
        return f"{cfg.macos_asset_prefix}{version}.dmg"
    return f"{cfg.asset_prefix}{version}.exe"


def parse_release(
    data: dict[str, Any], cfg: UpdatesConfig, current: str, platform: str = sys.platform
) -> UpdateInfo:
    """Đọc JSON của ``GET /repos/{repo}/releases/latest``."""
    tag = str(data.get("tag_name") or "")
    latest = parse_version(tag)
    mine = parse_version(current)
    if latest is None or mine is None:
        return UpdateInfo(current=current, latest=tag or None, error="bad_version")
    version = ".".join(map(str, latest))
    wanted = asset_name(cfg, version, platform)
    asset = next((a for a in data.get("assets") or [] if a.get("name") == wanted), None)
    url = str(asset.get("browser_download_url") or "") if asset else ""
    digest = str(asset.get("digest") or "") if asset else ""
    if url and not url.startswith(_download_prefix(cfg)):
        url = ""  # chỉ tải từ đúng repo đã cấu hình
    return UpdateInfo(
        current=current,
        latest=version,
        available=latest > mine and bool(url),
        page_url=str(data.get("html_url") or "") or None,
        notes=str(data.get("body") or "")[: cfg.notes_max_chars] or None,
        asset_name=wanted if url else None,
        asset_url=url or None,
        sha256=digest.removeprefix("sha256:").lower() if digest.startswith("sha256:") else None,
        error=None if url or latest <= mine else "no_installer",
    )


async def check_latest(
    http: httpx.AsyncClient, cfg: UpdatesConfig, current: str, user_agent: str
) -> UpdateInfo:
    if not cfg.enabled:
        return UpdateInfo(current=current, error="disabled")
    try:
        resp = await http.get(
            cfg.api_url.format(repo=cfg.repo),
            headers={"Accept": "application/vnd.github+json", "User-Agent": user_agent},
            timeout=cfg.timeout_s,
        )
    except httpx.HTTPError as exc:
        log.info("update_check_failed", extra={"error": type(exc).__name__})
        return UpdateInfo(current=current, error="network")
    if resp.status_code == 404:  # repo chưa có bản phát hành nào
        return UpdateInfo(current=current, error="no_release")
    if resp.status_code != 200:
        return UpdateInfo(current=current, error=f"http_{resp.status_code}")
    return parse_release(resp.json(), cfg, current)


async def download_installer(
    http: httpx.AsyncClient,
    info: UpdateInfo,
    dest_dir: Path,
    user_agent: str,
    progress: DownloadProgress | None = None,
) -> Path:
    progress = progress or DownloadProgress()
    progress.downloaded, progress.total = 0, None
    if not (info.available and info.asset_url and info.asset_name):
        raise AppError("update_not_available", "Không có bản cập nhật để cài", status=409)
    dest_dir.mkdir(parents=True, exist_ok=True)
    for old in [*dest_dir.glob("*.exe"), *dest_dir.glob("*.done")]:  # bản tải từ lần trước
        old.unlink(missing_ok=True)
    target = dest_dir / info.asset_name
    part = target.with_suffix(".part")
    sha = hashlib.sha256()
    try:
        async with http.stream(
            "GET", info.asset_url, headers={"User-Agent": user_agent}, follow_redirects=True, timeout=None
        ) as resp:
            if resp.status_code != 200:
                raise AppError(
                    "update_download_failed", f"Tải bản cập nhật lỗi HTTP {resp.status_code}", status=502
                )
            length = resp.headers.get("Content-Length", "")
            progress.total = int(length) if length.isdigit() else None
            with part.open("wb") as fh:
                async for chunk in resp.aiter_bytes():
                    sha.update(chunk)
                    fh.write(chunk)
                    progress.downloaded += len(chunk)
    except httpx.HTTPError as exc:
        part.unlink(missing_ok=True)
        raise AppError("update_download_failed", "Không tải được bản cập nhật", status=502) from exc
    if info.sha256 and sha.hexdigest() != info.sha256:
        part.unlink(missing_ok=True)
        raise AppError("update_checksum_mismatch", "File cập nhật không khớp SHA-256", status=502)
    part.replace(target)
    return target


def can_self_install() -> bool:
    """Chỉ bản đóng gói trên Windows thay được chính nó; chạy từ mã nguồn thì chỉ báo có bản mới."""
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def launch_installer(path: Path) -> None:
    """Chạy trình cài tách khỏi app (app sắp tự đóng; trình cài mở lại app khi xong)."""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    args = [str(path), *INSTALLER_ARGS, f"/LOG={path.with_name('install.log')}"]
    subprocess.Popen(args, creationflags=flags, close_fds=True)
