"""Điểm vào của bản đóng gói (``ChessCoach.exe``, macOS ``ChessCoach.app``).

Server chạy ở luồng nền, giao diện trong cửa sổ pywebview.

Cổng ngẫu nhiên, token mới mỗi lần chạy; cửa sổ mở ``/auth?token=...`` để nhận cookie rồi vào giao diện.
Đóng cửa sổ là dừng server (và Stockfish). Mở lần thứ hai khi app đang chạy: cửa sổ mới trỏ vào phiên bản
đang chạy (đọc ``runtime.json``), không khởi động server thứ hai.

Giao diện gọi ``window.pywebview.api.open_claude()`` để ghép khung chat claude.ai vào cạnh bàn cờ (tài khoản
claude.ai của người dùng; máy đã kết nối thiết bị thì Claude gọi được công cụ MCP của app). Cookie của WebView
được lưu trong thư mục dữ liệu nên đăng nhập claude.ai còn giữ giữa các lần mở app.
"""

from __future__ import annotations

import asyncio
import html
import logging
import os
import socket
import sys
import threading
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import uvicorn

from backend import __version__
from backend.app import serve
from backend.core.config import get_config
from backend.core.paths import data_dir, read_runtime
from backend.core.updates import EXIT_FOR_UPDATE
from backend.db.database import SchemaTooNew

log = logging.getLogger(__name__)

TITLE = "ChessCoach"
# Lần đầu sau khi cập nhật có thể phải sao lưu và nâng cấp DB lớn (kho puzzle ~1.5 GB): vài phút.
STARTUP_TIMEOUT_S = 30 * 60
STATUS_EVERY_S = 5
UPDATE_CLOSE_DELAY_S = 1.0
RELEASES_URL = f"https://github.com/{get_config().updates.repo}/releases/latest"
CLAUDE_URL = "https://claude.ai/new"
CLAUDE_HOST = "claude.ai"
# Popup đăng nhập (SSO) của claude.ai: phải mở trong app để trả kết quả về trang qua ``window.opener``.
LOGIN_POPUP_HOSTS = frozenset({"accounts.google.com", "appleid.apple.com"})
CLAUDE_TITLE = "Claude — ChessCoach"
CLAUDE_WIDTH = 600
CLAUDE_MIN_SIZE = (420, 480)
TASKBAR_ALLOWANCE = 48  # chừa thanh tác vụ khi không đọc được vùng làm việc của màn hình
MAIN_MIN_SIZE = (900, 640)

_PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
body{{font-family:-apple-system,'Segoe UI',sans-serif;display:flex;align-items:center;justify-content:center;
height:100vh;margin:0;background:#f6f7f9;color:#1f2328}}div{{text-align:center;max-width:640px}}
</style></head><body><div>{body}</div></body></html>"""


def _page(body: str) -> str:
    return _PAGE.format(body=body)


class ServerThread(threading.Thread):
    """Chạy ``serve()`` trong vòng lặp asyncio riêng; báo URL khi sẵn sàng."""

    def __init__(self) -> None:
        super().__init__(name="chesscoach-server", daemon=True)
        self.url: str | None = None
        self.server: uvicorn.Server | None = None
        self.error: BaseException | None = None
        self.other_gone = False  # phiên bản kia đã tắt trong lúc chờ: nên tự khởi động server
        self._announced = threading.Event()

    def _on_ready(self, url: str, server: uvicorn.Server | None) -> None:
        self.url, self.server = url, server
        self._announced.set()

    def run(self) -> None:
        try:
            asyncio.run(serve(dev=False, port=None, on_ready=self._on_ready))
        except BaseException as exc:  # báo lên cửa sổ thay vì chết lặng lẽ
            log.exception("server_crashed")
            self.error = exc
        finally:
            self._announced.set()

    def wait_ready(self, timeout: float, on_wait: Callable[[float, bool], None] | None = None) -> bool:
        """True khi có URL dùng được: server của mình đã khởi động xong, hoặc phiên bản khác đang chạy
        đã nhận kết nối. ``on_wait(giây_đã_chờ, là_phiên_bản_khác)`` được gọi định kỳ khi còn phải chờ."""
        start = time.monotonic()
        deadline = start + timeout
        if not self._announced.wait(timeout):
            return False
        last = start
        while not self._serving():
            if self.error is not None or time.monotonic() > deadline:
                return False
            if self.server is not None and not self.is_alive():
                return False
            if self.server is None and not self.url:
                return False
            if self.server is None and self.url and not _same_instance(self.url):
                self.other_gone = True
                return False
            now = time.monotonic()
            if on_wait is not None and now - last >= STATUS_EVERY_S:
                last = now
                on_wait(now - start, self.server is None)
            time.sleep(0.2)
        return bool(self.url) and self.error is None

    def _serving(self) -> bool:
        if self.server is not None:
            return bool(self.server.started)
        return self.url is not None and _accepts(self.url)

    def stop(self, timeout: float = 15) -> None:
        if self.server is not None:
            self.server.should_exit = True
        self.join(timeout)


def _accepts(url: str) -> bool:
    """Phiên bản đang chạy đã nhận kết nối chưa (cổng chỉ mở sau khi khởi động xong, kể cả nâng cấp DB)."""
    port = urlsplit(url).port
    if port is None:
        return False
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def _same_instance(url: str) -> bool:
    """``runtime.json`` vẫn trỏ vào cổng của ``url`` (phiên bản kia chưa tắt và chưa bị thay)."""
    info = read_runtime(data_dir())
    return info is not None and info.port == urlsplit(url).port


def _waiting_page(elapsed: float, other_instance: bool) -> str:
    minutes = int(elapsed // 60)
    seconds = int(elapsed % 60)
    who = "Phiên bản ChessCoach đang chạy chưa khởi động xong" if other_instance else "Đang khởi động"
    return _page(
        f"<h2>ChessCoach {html.escape(__version__)}</h2><p>{who}… ({minutes}:{seconds:02d})</p>"
        "<p>Lần mở đầu sau khi cập nhật, app sao lưu và nâng cấp dữ liệu; với kho puzzle lớn việc này"
        " có thể mất vài phút. <b>Đừng đóng cửa sổ.</b></p>"
    )


class DesktopApi:
    """Hàm giao diện gọi được qua ``window.pywebview.api`` (chỉ có ở bản desktop).

    ``open_claude`` ghép cửa sổ claude.ai vào cạnh phải cửa sổ chính như một khung chat bên bàn cờ
    (claude.ai cấm nhúng iframe: ``X-Frame-Options: SAMEORIGIN``). Cửa sổ chat bám theo cửa sổ chính khi
    di chuyển, đổi cỡ, thu nhỏ, khôi phục; đóng khung chat thì cửa sổ chính trở lại kích thước trước khi ghép.

    pywebview công bố mọi thuộc tính công khai cho trang, nên trạng thái để ở thuộc tính bắt đầu bằng ``_``.
    Chỉ gắn vào cửa sổ chính; cửa sổ claude.ai không có ``js_api``.
    """

    def __init__(self, webview: Any) -> None:
        self._webview = webview
        self._main: Any = None
        self._claude: Any = None
        self._main_before: tuple[int, int, int, int] | None = None  # x, y, rộng, cao trước khi ghép
        self._maximized = False
        self._closing = False
        self._lock = threading.RLock()

    def _bind(self, main: Any) -> None:
        """Gắn cửa sổ chính (gọi một lần trong ``main()``, trước ``webview.start``)."""
        self._main = main
        events = main.events
        events.moved += self._follow
        events.resized += self._follow
        events.maximized += self._on_maximized
        events.minimized += self._on_minimized
        events.restored += self._on_restored
        events.closed += self.close_claude  # đóng app thì đóng luôn khung chat

    def open_claude(self) -> bool:
        """Mở khung chat claude.ai cạnh bàn cờ, hoặc đưa khung đang mở lên trước. True khi thành công."""
        with self._lock:
            if self._claude is not None:
                try:
                    self._claude.restore()
                    self._claude.show()
                    self._claude.on_top = True  # đưa lên trước rồi trả lại như cũ
                    self._claude.on_top = False
                    self._follow()
                    return True
                except Exception:  # cửa sổ vừa đóng mà chưa kịp báo: tạo cửa sổ mới
                    log.warning("claude_window_focus_failed")
                    self._claude = None
            try:
                geometry = self._tile()
                self._claude = self._webview.create_window(
                    CLAUDE_TITLE, CLAUDE_URL, min_size=CLAUDE_MIN_SIZE, **geometry
                )
            except Exception:
                log.exception("claude_window_failed")
                return False
            window = self._claude
            window.events.closed += lambda: self._on_claude_closed(window)
            log.info("claude_window_opened")
            return True

    def close_claude(self) -> None:
        with self._lock:
            self._closing = True  # app đang đóng: không trả lại kích thước cửa sổ chính
            window, self._claude = self._claude, None
        if window is not None:
            try:
                window.destroy()
            except Exception:
                log.warning("claude_window_close_failed")

    def _tile(self) -> dict[str, int]:
        """Chia vùng làm việc của màn hình chứa cửa sổ chính: bàn cờ bên trái, khung chat bên phải.
        Trả vị trí, cỡ cho cửa sổ chat."""
        main = self._main
        if main is None:  # chưa gắn cửa sổ chính (test, hoặc lỗi khởi tạo): đặt mép phải màn hình chính
            x, y, width, height = self._work_area(None)
            chat = min(CLAUDE_WIDTH, max(CLAUDE_MIN_SIZE[0], width // 2))
            return {"x": x + width - chat, "y": y, "width": chat, "height": height}
        if self._maximized:
            main.restore()
            self._maximized = False
        self._main_before = (main.x, main.y, main.width, main.height)
        x, y, width, height = self._work_area(main)
        chat = min(CLAUDE_WIDTH, max(CLAUDE_MIN_SIZE[0], width // 3))
        board = max(MAIN_MIN_SIZE[0], width - chat)
        chat = max(CLAUDE_MIN_SIZE[0], width - board)  # màn hình hẹp: khung chat đè lên mép phải bàn cờ
        main.move(x, y)
        main.resize(board, height)
        return {"x": x + width - chat, "y": y, "width": chat, "height": height}

    def _work_area(self, main: Any) -> tuple[int, int, int, int]:
        """Vùng làm việc (trừ thanh tác vụ) của màn hình chứa ``main``; không đọc được thì vùng mặc định."""
        try:
            screens = list(self._webview.screens)
        except Exception:
            return 0, 0, 1920, 1040
        screen = screens[0]
        if main is not None:
            cx, cy = main.x + main.width // 2, main.y + main.height // 2
            for s in screens:
                if s.x <= cx < s.x + s.width and s.y <= cy < s.y + s.height:
                    screen = s
                    break
        frame = getattr(screen, "frame", None)
        try:  # WinForms: WorkingArea (Rectangle .NET)
            return int(frame.X), int(frame.Y), int(frame.Width), int(frame.Height)  # type: ignore[union-attr]
        except Exception:
            return screen.x, screen.y, screen.width, screen.height - TASKBAR_ALLOWANCE

    def _follow(self, *_args: object) -> None:
        """Đặt khung chat sát cạnh phải cửa sổ chính, cao bằng cửa sổ chính."""
        with self._lock:
            claude, main = self._claude, self._main
            if claude is None or main is None or self._maximized:
                return
            try:
                x, y, width, height = main.x, main.y, main.width, main.height
                claude.move(x + width, y)
                claude.resize(claude.width, height)
            except Exception:
                log.warning("claude_window_follow_failed")

    def _on_maximized(self) -> None:
        with self._lock:
            self._maximized = True
            if self._claude is not None:
                self._tile()  # phóng to khi đang ghép: chia màn hình thay vì che khung chat
                self._follow()

    def _on_minimized(self) -> None:
        with self._lock:
            if self._claude is not None:
                try:
                    self._claude.minimize()
                except Exception:
                    log.warning("claude_window_minimize_failed")

    def _on_restored(self) -> None:
        with self._lock:
            self._maximized = False
            if self._claude is not None:
                try:
                    self._claude.restore()
                except Exception:
                    log.warning("claude_window_restore_failed")
        self._follow()

    def _on_claude_closed(self, window: Any) -> None:
        with self._lock:
            if self._claude is not window:
                return
            self._claude = None
            before, self._main_before = self._main_before, None
            if self._closing or before is None or self._main is None:
                return
            try:
                x, y, width, height = before
                self._main.move(x, y)
                self._main.resize(width, height)
            except Exception:
                log.warning("main_window_restore_failed")


def _is_login_popup(source: str, target: str) -> bool:
    """Trang claude.ai mở popup đăng nhập của Google/Apple (chỉ https, đúng tên miền)."""
    src, dst = urlsplit(source), urlsplit(target)
    return (
        src.scheme == dst.scheme == "https"
        and src.hostname == CLAUDE_HOST
        and dst.hostname in LOGIN_POPUP_HOSTS
    )


def _keep_login_popups(edge_chrome: Any) -> None:
    """pywebview đưa mọi popup sang trình duyệt mặc định, làm đứt đăng nhập Google của claude.ai (trang
    trắng ``accounts.google.com/gsi/transform``). Popup đăng nhập thì để WebView2 tự mở cửa sổ (chung cookie,
    còn ``window.opener``); link khác vẫn sang trình duyệt."""
    original = edge_chrome.on_new_window_request

    def on_new_window_request(self: Any, sender: Any, args: Any) -> None:
        if _is_login_popup(str(sender.Source), str(args.get_Uri())):
            return  # không đặt Handled: WebView2 mở popup mặc định
        original(self, sender, args)

    edge_chrome.on_new_window_request = on_new_window_request


def _install_login_popups() -> None:
    """Gọi sau khi pywebview đã khởi động, trước khi mở khung chat (cửa sổ tạo sau mới nhận)."""
    if sys.platform != "win32":
        return
    try:
        from webview.platforms.edgechromium import EdgeChrome

        _keep_login_popups(EdgeChrome)
    except Exception:  # thiếu thì chỉ mất đăng nhập qua popup, app vẫn chạy
        log.exception("login_popup_patch_failed")


def _close_for_update(window: object) -> None:
    """Trình cài bản mới đã chạy: đóng cửa sổ (dừng server và Stockfish) để trình cài thay file."""
    EXIT_FOR_UPDATE.wait()
    time.sleep(UPDATE_CLOSE_DELAY_S)  # để giao diện kịp nhận phản hồi của /api/updates/install
    log.info("closing_for_update")
    window.destroy()  # type: ignore[attr-defined]


def _load(window: object, threads: list[ServerThread]) -> None:
    """Chạy ở luồng của pywebview sau khi cửa sổ hiện: chờ server rồi chuyển sang giao diện.
    ``threads[-1]`` là server hiện hành; nếu phiên bản kia tắt giữa chừng thì tự khởi động server mới."""

    def on_wait(elapsed: float, other: bool) -> None:
        try:
            window.load_html(_waiting_page(elapsed, other))  # type: ignore[attr-defined]
        except Exception:  # cửa sổ đang đóng: bỏ qua, vòng chờ tự kết thúc
            log.warning("waiting_page_failed")

    _install_login_popups()
    thread = threads[-1]
    for _ in range(3):
        if thread.wait_ready(STARTUP_TIMEOUT_S, on_wait) and thread.url:
            window.load_url(thread.url)  # type: ignore[attr-defined]
            threading.Thread(target=_close_for_update, args=(window,), daemon=True).start()
            return
        if not thread.other_gone:
            break
        log.info("other_instance_gone")
        thread = ServerThread()
        threads.append(thread)
        thread.start()
    if isinstance(thread.error, SchemaTooNew):
        window.load_html(  # type: ignore[attr-defined]
            _page(
                f"<h2>Cần cài bản ChessCoach mới hơn</h2><p>{html.escape(str(thread.error))}</p>"
                f'<p>Tải bản mới nhất tại <code>{RELEASES_URL}</code>. Dữ liệu của bạn vẫn còn nguyên.</p>'
                "<p><i>Your data was created by a newer ChessCoach. Install the latest version from the"
                " link above; your data is safe.</i></p>"
            )
        )
        return
    logs = html.escape(str(data_dir() / "logs" / "app.log"))
    reason = html.escape(repr(thread.error)) if thread.error else "timeout"
    window.load_html(  # type: ignore[attr-defined]
        _page(f"<h2>ChessCoach không khởi động được</h2><p>{reason}</p><p>Nhật ký: <code>{logs}</code></p>")
    )


def main() -> int:
    # App cửa sổ (PyInstaller --windowed) không có stdout/stderr: tránh lỗi khi thư viện ghi ra đó.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115

    import webview  # nạp muộn: chỉ bản desktop cần pywebview/pythonnet

    # Cho phép tải file từ trang (nút "Tải file .md" của gói dữ liệu cho chat AI); pywebview mặc định chặn.
    webview.settings["ALLOW_DOWNLOADS"] = True
    threads = [ServerThread()]
    threads[0].start()
    desktop_api = DesktopApi(webview)
    window = webview.create_window(
        TITLE,
        html=_page(f"<h2>ChessCoach {html.escape(__version__)}</h2><p>Đang khởi động…</p>"),
        width=1320,
        height=900,
        min_size=MAIN_MIN_SIZE,
        js_api=desktop_api,
    )
    assert window is not None  # create_window chỉ trả None khi không tạo được cửa sổ GUI
    desktop_api._bind(window)
    # Lưu cookie/localStorage (pywebview mặc định chạy riêng tư): giữ đăng nhập claude.ai giữa các lần mở.
    storage = data_dir() / "webview"
    storage.mkdir(parents=True, exist_ok=True)
    try:
        webview.start(_load, (window, threads), private_mode=False, storage_path=str(storage))
    finally:
        for thread in threads:
            thread.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
