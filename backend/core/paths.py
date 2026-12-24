"""Thư mục dữ liệu, ``runtime.json`` và khóa chỉ cho chạy một phiên bản app."""

from __future__ import annotations

import json
import os
import secrets
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

from backend.core.config import APP_ROOT

APP_NAME = "ChessCoach"


def data_dir(dev: bool = False) -> Path:
    """``%LOCALAPPDATA%\\ChessCoach`` (Windows), ``~/Library/Application Support/ChessCoach`` (macOS);
    chế độ phát triển dùng ``.devdata`` trong repo. Ghi đè bằng biến môi trường ``CHESSCOACH_DATA_DIR``."""
    if override := os.environ.get("CHESSCOACH_DATA_DIR"):
        return Path(override)
    if dev:
        return APP_ROOT / ".devdata"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / APP_NAME


MCP_EXECUTABLE = "chesscoach-mcp.exe" if sys.platform == "win32" else "chesscoach-mcp"


@dataclass(frozen=True)
class RuntimeInfo:
    port: int
    token: str
    pid: int

    def to_json(self) -> dict[str, Any]:
        return {"port": self.port, "token": self.token, "pid": self.pid}


def new_token() -> str:
    return secrets.token_urlsafe(32)


def write_runtime(directory: Path, info: RuntimeInfo) -> Path:
    """Ghi ``runtime.json`` (cổng + token) để MCP server đọc; ghi qua file tạm rồi đổi tên."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "runtime.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(info.to_json()), encoding="utf-8")
    tmp.replace(path)
    return path


def read_runtime(directory: Path) -> RuntimeInfo | None:
    path = directory / "runtime.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return RuntimeInfo(int(data["port"]), str(data["token"]), int(data["pid"]))
    except OSError, ValueError, KeyError:
        return None


def mcp_launch(directory: Path) -> dict[str, Any]:
    """Mục ``mcpServers`` cho ``claude_desktop_config.json``: bản đóng gói chạy ``chesscoach-mcp(.exe)``
    cạnh app (macOS: trong ``ChessCoach.app/Contents/MacOS``); khi chạy từ mã nguồn dùng python hiện tại.
    Dữ liệu không ở chỗ mặc định thì truyền qua biến môi trường."""
    if getattr(sys, "frozen", False):
        entry: dict[str, Any] = {"command": str(Path(sys.executable).with_name(MCP_EXECUTABLE))}
    else:
        entry = {"command": sys.executable, "args": ["-m", "mcp_server"]}
    if directory.resolve() != data_dir(False).resolve():
        entry["env"] = {"CHESSCOACH_DATA_DIR": str(directory.resolve())}
    return entry


def remove_runtime(directory: Path) -> None:
    (directory / "runtime.json").unlink(missing_ok=True)


class AlreadyRunning(RuntimeError):
    pass


class InstanceLock:
    """Khóa file độc quyền; mở app lần hai thì ``acquire`` ném ``AlreadyRunning``."""

    def __init__(self, directory: Path) -> None:
        self._path = directory / "app.lock"
        self._fh: IO[bytes] | None = None

    def acquire(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self._path, "a+b")  # noqa: SIM115 - giữ mở suốt vòng đời app
        try:
            if sys.platform == "win32":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            fh.close()
            raise AlreadyRunning("ChessCoach đang chạy") from exc
        self._fh = fh

    def release(self) -> None:
        if self._fh is None:
            return
        try:
            if sys.platform == "win32":
                import msvcrt

                self._fh.seek(0)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            self._fh.close()
            self._fh = None
