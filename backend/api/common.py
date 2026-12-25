"""Phụ thuộc chung của API: lấy context, xác thực token local, định dạng lỗi.

Mọi lời gọi ``/api`` phải có token (header ``Authorization: Bearer`` hoặc cookie ``cc_token``).
Cửa sổ app nhận cookie qua ``/auth?token=...`` lúc mở; MCP server dùng header.

Handler đều là ``async def``: truy vấn ngắn và lệnh ghi chạy trên luồng của event loop với ``ctx.conn`` (một
kết nối, không tranh chấp transaction giữa các luồng). Truy vấn nặng đi qua ``ctx.db`` (backend/db/access.py).
"""

from __future__ import annotations

import secrets

from fastapi import HTTPException, Request, WebSocket
from fastapi.responses import JSONResponse

from backend.context import AppContext
from backend.core.errors import AppError, error_body

__all__ = ["COOKIE", "AppError", "error_body", "get_ctx", "require_token", "websocket_authorized"]

COOKIE = "cc_token"


async def app_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    return JSONResponse(error_body(exc.code, exc.message, exc.details), status_code=exc.status)


def get_ctx(request: Request) -> AppContext:
    ctx: AppContext = request.app.state.ctx
    return ctx


def _token_ok(ctx: AppContext, header: str | None, cookie: str | None, query: str | None = None) -> bool:
    supplied = None
    if header and header.lower().startswith("bearer "):
        supplied = header[7:].strip()
    supplied = supplied or cookie or query
    return supplied is not None and secrets.compare_digest(supplied, ctx.token)


async def require_token(request: Request) -> None:
    ctx = get_ctx(request)
    if not _token_ok(ctx, request.headers.get("Authorization"), request.cookies.get(COOKIE)):
        raise HTTPException(
            status_code=401, detail=error_body("unauthorized", "Thiếu hoặc sai token")["error"]
        )


def websocket_authorized(ws: WebSocket) -> bool:
    ctx: AppContext = ws.app.state.ctx
    return _token_ok(
        ctx, ws.headers.get("Authorization"), ws.cookies.get(COOKIE), ws.query_params.get("token")
    )
