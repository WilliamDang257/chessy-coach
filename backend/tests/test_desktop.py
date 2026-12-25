"""Bản desktop: server chạy ở luồng nền và báo URL cho cửa sổ pywebview."""

from __future__ import annotations

import logging
import socket
from pathlib import Path

import pytest
import uvicorn

from backend import app as app_module
from backend.core.paths import InstanceLock, RuntimeInfo, remove_runtime, write_runtime
from backend.desktop import CLAUDE_URL, DesktopApi, ServerThread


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


async def test_serve_refuses_db_from_newer_app(data_dir: Path) -> None:
    """DB do bản mới hơn tạo: serve() ném ``SchemaTooNew`` (hiện lên cửa sổ) và nhả khóa."""
    import sqlite3

    from backend.db.database import SchemaTooNew, list_migrations

    conn = sqlite3.connect(data_dir / "chesscoach.db")
    conn.execute(f"PRAGMA user_version = {len(list_migrations()) + 5}")
    conn.close()
    with pytest.raises(SchemaTooNew):
        await app_module.serve(False, None, on_ready=lambda *_: None)
    lock = InstanceLock(data_dir)
    lock.acquire()  # khóa đã được nhả
    lock.release()


def test_load_shows_newer_version_page(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend import desktop

    monkeypatch.setattr(desktop, "_install_login_popups", lambda: None)
    from backend.db.database import SchemaTooNew

    class Window:
        html = ""

        def load_html(self, text: str) -> None:
            self.html = text

    thread = ServerThread()
    thread.error = SchemaTooNew(9, 8)
    monkeypatch.setattr(thread, "wait_ready", lambda *_a, **_k: False)
    window = Window()
    desktop._load(window, [thread])
    assert "bản ChessCoach mới hơn" in window.html and desktop.RELEASES_URL in window.html


def test_data_dir_per_platform(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from backend.core import paths

    monkeypatch.delenv("CHESSCOACH_DATA_DIR", raising=False)
    monkeypatch.setattr(paths.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(paths.sys, "platform", "darwin")
    assert paths.data_dir() == tmp_path / "Library" / "Application Support" / "ChessCoach"
    monkeypatch.setattr(paths.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert paths.data_dir() == tmp_path / "Local" / "ChessCoach"


def test_engine_path_adds_exe_only_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.core import config

    engine = config.load_config().engine
    monkeypatch.setattr(config.sys, "platform", "darwin")
    assert engine.resolved_path().name == "stockfish"
    monkeypatch.setattr(config.sys, "platform", "win32")
    assert engine.resolved_path().name == "stockfish.exe"


class _Event:
    def __init__(self) -> None:
        self.handlers: list[object] = []

    def __iadd__(self, handler: object) -> _Event:
        self.handlers.append(handler)
        return self

    def fire(self, *args: object) -> None:
        for handler in self.handlers:
            handler(*args)  # type: ignore[operator]


class _Events:
    def __init__(self) -> None:
        for name in ("closed", "moved", "resized", "maximized", "minimized", "restored"):
            setattr(self, name, _Event())


class _FakeWindow:
    def __init__(self, title: str, url: str, **kwargs: object) -> None:
        self.title, self.url, self.kwargs = title, url, kwargs
        self.events = _Events()
        self.calls: list[str] = []
        self.on_top = False
        self.x = int(kwargs.get("x", 100))  # type: ignore[call-overload]
        self.y = int(kwargs.get("y", 50))  # type: ignore[call-overload]
        self.width = int(kwargs.get("width", 1320))  # type: ignore[call-overload]
        self.height = int(kwargs.get("height", 900))  # type: ignore[call-overload]

    def move(self, x: int, y: int) -> None:
        self.x, self.y = x, y

    def resize(self, width: int, height: int) -> None:
        self.width, self.height = width, height

    def restore(self) -> None:
        self.calls.append("restore")

    def show(self) -> None:
        self.calls.append("show")

    def minimize(self) -> None:
        self.calls.append("minimize")

    def destroy(self) -> None:
        self.calls.append("destroy")


class _WorkingArea:
    X, Y, Width, Height = 0, 0, 1920, 1040


class _FakeScreen:
    x, y, width, height = 0, 0, 1920, 1080
    frame: object = None


class _FakeWebview:
    def __init__(self, frame: object = None) -> None:
        self.windows: list[_FakeWindow] = []
        screen = _FakeScreen()
        screen.frame = frame
        self.screens = [screen]

    def create_window(self, title: str, url: str, **kwargs: object) -> _FakeWindow:
        window = _FakeWindow(title, url, **kwargs)
        self.windows.append(window)
        return window


def _docked() -> tuple[DesktopApi, _FakeWindow, _FakeWebview]:
    webview = _FakeWebview(_WorkingArea())
    main = _FakeWindow("ChessCoach", "")
    desktop_api = DesktopApi(webview)
    desktop_api._bind(main)
    assert desktop_api.open_claude()
    return desktop_api, main, webview


def test_open_claude_creates_one_window_at_right_edge() -> None:
    webview = _FakeWebview()
    desktop_api = DesktopApi(webview)
    assert desktop_api.open_claude()
    assert desktop_api.open_claude()  # lần hai chỉ đưa cửa sổ cũ lên trước
    assert len(webview.windows) == 1
    window = webview.windows[0]
    assert window.url == CLAUDE_URL
    assert window.x + window.width == 1920
    assert "js_api" not in window.kwargs  # trang claude.ai không được gọi hàm của app
    assert window.calls == ["restore", "show"]


def test_open_claude_tiles_board_and_chat() -> None:
    _api, main, webview = _docked()
    chat = webview.windows[0]
    assert (main.x, main.y, main.height) == (0, 0, 1040)  # vùng làm việc, trừ thanh tác vụ
    assert chat.x == main.width
    assert chat.x + chat.width == 1920
    assert chat.height == 1040


def test_chat_follows_main_window() -> None:
    _api, main, webview = _docked()
    chat = webview.windows[0]
    main.move(200, 30)
    main.events.moved.fire(200, 30)
    main.resize(1000, 700)
    main.events.resized.fire(1000, 700)
    assert (chat.x, chat.y, chat.height) == (1200, 30, 700)
    main.events.minimized.fire()
    main.events.restored.fire()
    assert chat.calls[-2:] == ["minimize", "restore"]


def test_closing_chat_restores_main_size() -> None:
    _api, main, webview = _docked()
    webview.windows[0].events.closed.fire()
    assert (main.x, main.y, main.width, main.height) == (100, 50, 1320, 900)


def test_closing_app_keeps_main_size_and_closes_chat() -> None:
    _api, main, webview = _docked()
    chat = webview.windows[0]
    main.events.closed.fire()
    chat.events.closed.fire()
    assert chat.calls == ["destroy"]
    assert main.x == 0  # không kéo cửa sổ chính về chỗ cũ lúc app đang đóng


def test_open_claude_after_close_makes_new_window() -> None:
    webview = _FakeWebview()
    desktop_api = DesktopApi(webview)
    desktop_api.open_claude()
    webview.windows[0].events.closed.fire()
    desktop_api.open_claude()
    assert len(webview.windows) == 2


def test_close_claude_destroys_open_window() -> None:
    webview = _FakeWebview()
    desktop_api = DesktopApi(webview)
    desktop_api.close_claude()  # chưa mở: không lỗi
    desktop_api.open_claude()
    desktop_api.close_claude()
    assert webview.windows[0].calls == ["destroy"]


@pytest.mark.parametrize(
    ("source", "target", "in_app"),
    [
        ("https://claude.ai/login", "https://accounts.google.com/gsi/select?x=1", True),
        ("https://claude.ai/login", "https://appleid.apple.com/auth/authorize", True),
        ("https://claude.ai/new", "https://example.com/", False),
        ("https://claude.ai/login", "https://accounts.google.com.evil.example/", False),
        ("https://claude.ai/login", "http://accounts.google.com/", False),
        ("https://evil.example/", "https://accounts.google.com/", False),
    ],
)
def test_only_login_popups_stay_in_app(source: str, target: str, in_app: bool) -> None:
    from backend.desktop import _keep_login_popups

    external: list[str] = []

    class Edge:
        def on_new_window_request(self, sender: object, args: _Args) -> None:
            external.append(args.get_Uri())

    class _Sender:
        Source = source

    class _Args:
        def get_Uri(self) -> str:
            return target

    _keep_login_popups(Edge)
    Edge().on_new_window_request(_Sender(), _Args())
    assert external == ([] if in_app else [target])


def test_desktop_api_exposes_only_public_methods() -> None:
    public = {name for name in dir(DesktopApi(_FakeWebview())) if not name.startswith("_")}
    assert public == {"open_claude", "close_claude"}
