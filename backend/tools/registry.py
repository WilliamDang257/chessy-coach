"""Tool registry: khai báo một lần, dùng chung cho MCP server (``POST /api/tools/{name}``) và chat trong app.

Mỗi công cụ có tên, mô tả ngắn, tham số (Pydantic → JSON Schema), hàm xử lý và ngân sách token.
Registry kiểm tra tham số, chạy hàm xử lý, cắt kết quả theo ngân sách và ghi ``tool_log``.
Lỗi luôn trả theo định dạng chung ``{"error": {code, message, details}}`` để Claude tự sửa rồi gọi lại.
"""

from __future__ import annotations

import json
import logging
import math
import sqlite3
import time
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from backend.core.config import ToolsConfig
from backend.core.errors import AppError, error_body
from backend.db.database import utcnow

if TYPE_CHECKING:
    from backend.context import AppContext

log = logging.getLogger(__name__)

Caller = Literal["mcp", "chat", "app"]
Handler = Callable[["AppContext", Any], Awaitable[dict[str, Any]]]
current_caller: ContextVar[Caller] = ContextVar(
    "tool_caller", default="mcp"
)  # ai đang gọi, cho hàm xử lý cần biết


class Params(BaseModel):
    """Lớp cơ sở cho tham số công cụ: từ chối trường lạ để Claude biết mình gọi sai."""

    model_config = ConfigDict(extra="forbid")


@dataclass(frozen=True)
class Tool:
    name: str
    group: str
    description: str
    params: type[Params]
    handler: Handler | None  # None: đã khai báo nhưng chưa làm (trả not_implemented)

    def schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": _strip_titles(self.params.model_json_schema()),
        }


def _strip_titles(node: Any) -> Any:
    """Bỏ ``title`` do Pydantic sinh để định nghĩa công cụ gọn (tốn token mỗi lượt hỏi)."""
    if isinstance(node, dict):
        return {k: _strip_titles(v) for k, v in node.items() if k != "title"}
    if isinstance(node, list):
        return [_strip_titles(v) for v in node]
    return node


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def estimate_tokens(value: Any, chars_per_token: int) -> int:
    return math.ceil(len(_dumps(value)) / chars_per_token)


def _longest_list(node: Any) -> list[Any] | None:
    """Danh sách (lồng ở bất kỳ đâu) có JSON dài nhất và còn phần tử để bỏ."""
    best: list[Any] | None = None
    best_len = 0

    def walk(n: Any) -> None:
        nonlocal best, best_len
        if isinstance(n, list):
            size = len(_dumps(n))
            if n and size > best_len:
                best, best_len = n, size
            for v in n:
                walk(v)
        elif isinstance(n, dict):
            for v in n.values():
                walk(v)

    walk(node)
    return best


def fit_budget(result: dict[str, Any], budget: int, chars_per_token: int) -> tuple[dict[str, Any], bool]:
    """Cắt kết quả cho vừa ngân sách: bỏ dần phần tử cuối của danh sách dài nhất (danh sách luôn xếp quan
    trọng trước). Trả (kết quả, đã cắt hay chưa)."""
    if estimate_tokens(result, chars_per_token) <= budget:
        return result, False
    out: dict[str, Any] = json.loads(_dumps(result))  # bản sao sâu
    out["truncated"] = True
    while estimate_tokens(out, chars_per_token) > budget:
        target = _longest_list(out)
        if target is None:
            break
        target.pop()
    return out, True


class ToolRegistry:
    def __init__(self, tools: list[Tool], cfg: ToolsConfig) -> None:
        names = [t.name for t in tools]
        if len(names) != len(set(names)):
            raise ValueError("Tên công cụ bị trùng")
        self._tools = {t.name: t for t in tools}
        self._cfg = cfg

    @property
    def names(self) -> list[str]:
        return list(self._tools)

    def schemas(self) -> list[dict[str, Any]]:
        return [t.schema() for t in self._tools.values()]

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    async def call(
        self, ctx: AppContext, name: str, args: dict[str, Any] | None, *, caller: Caller = "mcp"
    ) -> dict[str, Any]:
        started = time.monotonic()
        truncated = False
        tool = self._tools.get(name)
        try:
            if tool is None:
                raise AppError("unknown_tool", f"Không có công cụ {name}", details={"tools": self.names})
            try:
                params = tool.params.model_validate(args or {})
            except ValidationError as exc:
                raise AppError(
                    "invalid_params",
                    f"Tham số không hợp lệ cho {name}",
                    details={"errors": [_error_text(e) for e in exc.errors()]},
                ) from exc
            if tool.handler is None:
                raise AppError(
                    "not_implemented",
                    f"{name} chưa có trong phiên bản này; hãy nói rõ với người dùng tính năng chưa có",
                )
            token = current_caller.set(caller)
            try:
                raw = await tool.handler(ctx, params)
            finally:
                current_caller.reset(token)
            result, truncated = fit_budget(raw, self._cfg.budget(name), self._cfg.chars_per_token)
            error_code = None
        except AppError as exc:
            result = error_body(exc.code, exc.message, exc.details)
            error_code = exc.code
        except Exception:
            log.exception("Công cụ %s lỗi", name)
            result = error_body("internal_error", f"{name} gặp lỗi bên trong; thử lại hoặc báo người dùng")
            error_code = "internal_error"
        _log_call(ctx.conn, name, caller, result, started, error_code, truncated, self._cfg)
        return result


def _error_text(err: Any) -> str:
    loc = ".".join(str(p) for p in err.get("loc", ())) or "(gốc)"
    return f"{loc}: {err.get('msg', '')}"


def _log_call(
    conn: sqlite3.Connection,
    name: str,
    caller: Caller,
    result: dict[str, Any],
    started: float,
    error_code: str | None,
    truncated: bool,
    cfg: ToolsConfig,
) -> None:
    """Ghi số liệu lời gọi (không ghi tham số hay nội dung kết quả)."""
    try:
        conn.execute(
            "INSERT INTO tool_log (ts, tool, caller, est_tokens, ms, error_code, truncated)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (utcnow(), name, caller, estimate_tokens(result, cfg.chars_per_token),
             round((time.monotonic() - started) * 1000), error_code, int(truncated)),
        )  # fmt: skip
    except sqlite3.Error:
        log.exception("Không ghi được tool_log")
