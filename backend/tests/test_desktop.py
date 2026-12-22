"""Bản desktop: server chạy ở luồng nền và báo URL cho cửa sổ pywebview."""

from __future__ import annotations

import logging
import socket
from pathlib import Path

import pytest
import uvicorn

from backend import app as app_module
from backend.core.paths import InstanceLock, RuntimeInfo, remove_runtime, write_runtime
from backend.desktop import ServerThread


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CHESSCOACH_DATA_DIR", str(tmp_path))
    # serve() cấu hình logging gốc; tránh ghi file log của test vào thư mục khác
    monkeypatch.setattr(app_module, "setup_logging", lambda _dir: None)
    return tmp_path


async def test_serve_reports_running_instance(data_dir: Path) -> None:
    lock = InstanceLock(data_dir)
    lock.acquire()
    write_runtime(data_dir, RuntimeInfo(51234, "tok", 1))
    seen: list[tuple[str, uvicorn.Server | None]] = []
    try:
        await app_module.serve(False, None, on_ready=lambda url, server: seen.append((url, server)))
    finally:
        lock.release()
    assert seen == [("http://127.0.0.1:51234/auth?token=tok", None)]


async def test_serve_running_instance_without_runtime(data_dir: Path) -> None:
    lock = InstanceLock(data_dir)
    lock.acquire()
    seen: list[str] = []
    try:
        await app_module.serve(False, None, on_ready=lambda url, _server: seen.append(url))
    finally:
        lock.release()
    assert seen == [""]


def test_server_thread_uses_existing_instance(data_dir: Path) -> None:
    lock = InstanceLock(data_dir)
    lock.acquire()
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        write_runtime(data_dir, RuntimeInfo(port, "tok", 1))
        try:
            thread = ServerThread()
            thread.start()
            assert thread.wait_ready(10)
            thread.join(10)
        finally:
            lock.release()
    assert thread.url == f"http://127.0.0.1:{port}/auth?token=tok"
    assert thread.server is None


def test_server_thread_waits_for_existing_instance_to_listen(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Phiên bản kia còn đang nâng cấp DB (cổng chưa mở): chờ và báo trạng thái thay vì mở trang lỗi."""
    monkeypatch.setattr("backend.desktop.STATUS_EVERY_S", 0)
    lock = InstanceLock(data_dir)
    lock.acquire()
    with socket.socket() as reserved:  # cổng đã giữ nhưng chưa listen, như lúc server đang khởi động
        reserved.bind(("127.0.0.1", 0))
        write_runtime(data_dir, RuntimeInfo(reserved.getsockname()[1], "tok", 1))
        waits: list[bool] = []
        try:
            thread = ServerThread()
            thread.start()
            assert not thread.wait_ready(1.5, lambda _elapsed, other: waits.append(other))
            thread.join(10)
        finally:
            lock.release()
    assert waits and all(waits)


def test_server_thread_reports_crash(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def boom(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("no port")

    monkeypatch.setattr("backend.desktop.serve", boom)
    thread = ServerThread()
    with caplog.at_level(logging.ERROR):
        thread.start()
        assert not thread.wait_ready(5)
        thread.join(5)
    assert isinstance(thread.error, RuntimeError)
    assert "server_crashed" in caplog.text


def test_server_thread_notices_existing_instance_exit(data_dir: Path) -> None:
    """Phiên bản kia tắt (xoá runtime.json) khi đang chờ: báo ``other_gone`` để cửa sổ tự chạy server."""
    lock = InstanceLock(data_dir)
    lock.acquire()
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        write_runtime(data_dir, RuntimeInfo(reserved.getsockname()[1], "tok", 1))
        try:
            thread = ServerThread()
            thread.start()
            thread.join(10)
            remove_runtime(data_dir)
            assert not thread.wait_ready(5)
        finally:
            lock.release()
    assert thread.other_gone
