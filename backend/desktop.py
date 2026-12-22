"""Điểm vào của bản đóng gói (``ChessCoach.exe``): server chạy ở luồng nền, giao diện trong cửa sổ pywebview.

Cổng ngẫu nhiên, token mới mỗi lần chạy; cửa sổ mở ``/auth?token=...`` để nhận cookie rồi vào giao diện.
Đóng cửa sổ là dừng server (và Stockfish). Mở lần thứ hai khi app đang chạy: cửa sổ mới trỏ vào phiên bản
đang chạy (đọc ``runtime.json``), không khởi động server thứ hai.
"""

from __future__ import annotations

import asyncio
import html
import logging
import os
import sys
import threading
import time

import uvicorn

from backend import __version__
from backend.app import serve
from backend.core.paths import data_dir

log = logging.getLogger(__name__)

TITLE = "ChessCoach"
STARTUP_TIMEOUT_S = 120  # lần chạy đầu nạp cây khai cuộc vào DB mất vài giây

_PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
body{{font-family:'Segoe UI',sans-serif;display:flex;align-items:center;justify-content:center;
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

    def wait_ready(self, timeout: float) -> bool:
        """True khi có URL dùng được: server của mình đã khởi động xong, hoặc phiên bản khác đang chạy."""
        deadline = time.monotonic() + timeout
        if not self._announced.wait(timeout):
            return False
        while self.server is not None and not self.server.started:
            if self.error is not None or not self.is_alive() or time.monotonic() > deadline:
                return False
            time.sleep(0.05)
        return bool(self.url) and self.error is None

    def stop(self, timeout: float = 15) -> None:
        if self.server is not None:
            self.server.should_exit = True
        self.join(timeout)


def _load(window: object, thread: ServerThread) -> None:
    """Chạy ở luồng của pywebview sau khi cửa sổ hiện: chờ server rồi chuyển sang giao diện."""
    if thread.wait_ready(STARTUP_TIMEOUT_S) and thread.url:
        window.load_url(thread.url)  # type: ignore[attr-defined]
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
    thread = ServerThread()
    thread.start()
    window = webview.create_window(
        TITLE,
        html=_page(f"<h2>ChessCoach {html.escape(__version__)}</h2><p>Đang khởi động…</p>"),
        width=1320,
        height=900,
        min_size=(900, 640),
    )
    try:
        webview.start(_load, (window, thread))
    finally:
        thread.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
