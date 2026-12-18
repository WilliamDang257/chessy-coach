"""Gọi backend của app qua HTTP: đọc ``runtime.json`` (cổng + token) mỗi lần gọi.

Đọc lại mỗi lần vì app có thể được mở lại (cổng và token đổi) khi Claude Desktop vẫn giữ tiến trình MCP.
Không ghi token vào log.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

import httpx

from backend.core.paths import RuntimeInfo, read_runtime

APP_NOT_RUNNING = "app_not_running"
NOT_RUNNING_MESSAGE = {
    "vi": "ChessCoach chưa mở. Hãy mở ChessCoach rồi hỏi lại.",
    "en": "ChessCoach is not running. Please open ChessCoach and ask again.",
}


class AppUnavailable(Exception):
    """App chưa mở, đã tắt, hoặc token cũ không còn hợp lệ."""


class Api(Protocol):
    async def get(self, path: str, params: dict[str, str] | None = None) -> dict[str, Any]: ...

    async def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]: ...


def not_running_error(lang: str = "vi") -> dict[str, Any]:
    message = NOT_RUNNING_MESSAGE.get(lang, NOT_RUNNING_MESSAGE["vi"])
    return {"error": {"code": APP_NOT_RUNNING, "message": message, "details": {}}}


class HttpApi:
    """Client thật: ``http://127.0.0.1:<port>/api`` với ``Authorization: Bearer <token>``."""

    def __init__(
        self, data_dir: Path, timeout_s: float, runtime: Callable[[Path], RuntimeInfo | None] = read_runtime
    ):
        self._dir = data_dir
        self._timeout = timeout_s
        self._runtime = runtime

    def _info(self) -> RuntimeInfo:
        info = self._runtime(self._dir)
        if info is None:
            raise AppUnavailable
        return info

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        info = self._info()
        url = f"http://127.0.0.1:{info.port}/api{path}"
        headers = {"Authorization": f"Bearer {info.token}"}
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as http:
                resp = await http.request(method, url, headers=headers, **kwargs)
        except httpx.TransportError as exc:  # cổng đóng: app đã tắt nhưng chưa xóa runtime.json
            raise AppUnavailable from exc
        if resp.status_code == 401:  # token cũ của phiên trước
            raise AppUnavailable
        resp.raise_for_status()
        data: dict[str, Any] = resp.json()
        return data

    async def get(self, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        return await self._request("GET", path, params=params)

    async def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", path, json=body)
