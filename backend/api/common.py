"""Phụ thuộc chung của API: lấy context, xác thực token local, định dạng lỗi.

Mọi lời gọi ``/api`` phải có token (header ``Authorization: Bearer`` hoặc cookie ``cc_token``).
Cửa sổ app nhận cookie qua ``/auth?token=...`` lúc mở; MCP server dùng header.

Handler đều là ``async def`` để mọi truy vấn SQLite chạy trên luồng của event loop (một kết nối,
không tranh chấp transaction giữa các luồng). Truy vấn ở đây đều ngắn.
"""

from __future__ import annotations

import secrets
from typing import Any

from fastapi import HTTPException, Request, WebSocket
from fastapi.responses import JSONResponse

from backend.context import AppContext

COOKIE = "cc_token"


class AppError(Exception):
    """Lỗi nghiệp vụ, trả về theo định dạng chung ``{"error": {code, message, details}}``."""

    def __init__(
        self, code: str, message: str, status: int = 400, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details or {}


def error_body(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"code": code, "message": message}
    if details:
        body["details"] = details
    return {"error": body}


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
