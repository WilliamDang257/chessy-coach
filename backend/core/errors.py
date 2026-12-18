"""Lỗi nghiệp vụ dùng chung cho API REST và tool registry: ``{"error": {code, message, details}}``."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Lỗi có mã ổn định; mã dành cho Claude được viết để có thể tự sửa tham số rồi gọi lại."""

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
