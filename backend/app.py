"""Điểm vào của backend: FastAPI + vòng đời app.

Chạy khi phát triển: ``python -m backend.app --dev`` (cổng cố định 8765, dữ liệu ở ``.devdata``).
Mở ``http://127.0.0.1:8765/auth?token=<token in ra màn hình>`` để trình duyệt nhận cookie.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import socket
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.api import chat, routes, study, ws
from backend.api.common import COOKIE, AppError, app_error_handler, error_body
from backend.context import AppContext
from backend.core.config import APP_ROOT, get_config
from backend.core.logs import setup_logging
from backend.core.paths import (
    AlreadyRunning,
    InstanceLock,
    RuntimeInfo,
    data_dir,
    new_token,
    read_runtime,
    remove_runtime,
    write_runtime,
)
from backend.core.secrets_store import KeyringStore
from backend.db.database import SchemaTooNew, check_schema

log = logging.getLogger(__name__)
UI_DIR = APP_ROOT / "backend" / "ui"  # frontend đã build (vite build) đặt ở đây khi đóng gói
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver"]


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    if isinstance(exc.detail, dict) and "code" in exc.detail:
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
    return JSONResponse(error_body(f"http_{exc.status_code}", str(exc.detail)), status_code=exc.status_code)


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = [{"loc": list(e.get("loc", [])), "msg": e.get("msg")} for e in exc.errors()]
    return JSONResponse(
        error_body("invalid_request", "Tham số không hợp lệ", {"errors": errors}), status_code=422
    )


def create_app(ctx: AppContext, *, manage_lifecycle: bool = True, run_background: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if manage_lifecycle:
            await ctx.start(run_background=run_background)
        try:
            yield
        finally:
            if manage_lifecycle:
                await ctx.stop()

    app = FastAPI(
        title="ChessCoach", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json"
    )
    app.state.ctx = ctx
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.include_router(routes.router)
    app.include_router(chat.router)
    app.include_router(study.router)
    app.include_router(ws.router)

    @app.get("/auth", include_in_schema=False)
    async def auth(token: str) -> Response:
        """Cửa sổ app mở URL này một lần để nhận cookie phiên (HttpOnly)."""
        import secrets

        if not secrets.compare_digest(token, ctx.token):
            raise HTTPException(status_code=401, detail=error_body("unauthorized", "Sai token")["error"])
        resp = RedirectResponse("/", status_code=303)
        resp.set_cookie(COOKIE, token, httponly=True, samesite="strict")
        return resp

    if UI_DIR.is_dir():

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str) -> Response:
            target = (UI_DIR / path).resolve()
            if path and target.is_file() and UI_DIR.resolve() in target.parents:
                return FileResponse(target)
            return FileResponse(UI_DIR / "index.html")

    return app


def _bind(port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
    sock.set_inheritable(True)
    return sock


ReadyCallback = Callable[[str, uvicorn.Server | None], None]


async def serve(dev: bool, port: int | None, on_ready: ReadyCallback | None = None) -> None:
    """Chạy server tới khi dừng. ``on_ready(url, server)`` được gọi trước khi phục vụ (``server`` là
    ``None`` nếu đã có phiên bản khác đang chạy: khi đó ``url`` trỏ tới phiên bản đó, nếu đọc được)."""
    cfg = get_config()
    ddir = data_dir(dev)
    setup_logging(ddir / "logs")
    lock = InstanceLock(ddir)
    try:
        lock.acquire()
    except AlreadyRunning:
        log.info("already_running")
        info = read_runtime(ddir)
        if on_ready is not None:
            on_ready(f"http://127.0.0.1:{info.port}/auth?token={info.token}" if info else "", None)
        else:
            print("ChessCoach đang chạy.", file=sys.stderr)
        return
    try:
        check_schema(ddir / "chesscoach.db")
    except SchemaTooNew:
        lock.release()
        raise
    token = os.environ.get("CHESSCOACH_DEV_TOKEN") if dev else None
    ctx = AppContext(
        cfg=cfg, data_dir=ddir, secrets=KeyringStore(), token=token or new_token(), study_drafts=dev
    )
    sock = _bind(port if port is not None else (cfg.server.dev_port if dev else 0))
    actual_port = sock.getsockname()[1]
    app = create_app(ctx)
    server = uvicorn.Server(uvicorn.Config(app, log_config=None))
    write_runtime(ddir, RuntimeInfo(actual_port, ctx.token, os.getpid()))
    url = f"http://127.0.0.1:{actual_port}/auth?token={ctx.token}"
    log.info("server_started", extra={"port": actual_port, "data_dir": str(ddir)})
    if dev:  # chỉ khi phát triển; bản đóng gói tự mở cửa sổ, không in token
        print(f"ChessCoach: mở {url}", file=sys.stderr)
    if on_ready is not None:
        on_ready(url, server)
    try:
        await server.serve(sockets=[sock])
    finally:
        remove_runtime(ddir)
        lock.release()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="chesscoach")
    parser.add_argument("--dev", action="store_true", help="cổng cố định, dữ liệu ở .devdata")
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args(argv)
    asyncio.run(serve(args.dev, args.port))
    return 0


if __name__ == "__main__":
    sys.exit(main())
