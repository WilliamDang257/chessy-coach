"""Giao diện chung của các adapter LLM.

Một ``Conversation`` là vòng hỏi đáp của MỘT câu hỏi: giữ tin nhắn ở đúng định dạng của hãng và chỉ thêm vào
cuối
(khối suy nghĩ của model chỉ còn hợp lệ khi phần trước nó không đổi). Câu hỏi sau mở ``Conversation`` mới từ
lịch sử
dạng chữ, nên đổi hãng giữa cuộc chat được.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from backend.core.config import ChatModel
from backend.core.errors import AppError

Provider = Literal["anthropic", "openai", "gemini"]
PROVIDERS: tuple[Provider, ...] = ("anthropic", "openai", "gemini")
Stop = Literal["end", "tools", "max_tokens", "refusal"]


@dataclass(frozen=True)
class Usage:
    """``input_tokens`` là tổng đầu vào, gồm cả phần đọc cache và ghi cache."""

    input_tokens: int = 0
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass(frozen=True)
class Turn:
    stop: Stop
    text: str
    usage: Usage
    calls: list[ToolCall] = field(default_factory=list)


@dataclass(frozen=True)
class ChatRequest:
    model: str
    system: str
    tools: list[dict[str, Any]]  # {name, description, input_schema} từ tool registry
    history: list[tuple[Literal["user", "assistant"], str]]
    question: str
    max_output_tokens: int
    timeout_s: float
    effort: str


class Conversation(Protocol):
    async def step(self) -> Turn:
        """Gọi model một lần; câu trả lời được nối vào hội thoại."""
        ...

    def add_tool_results(self, results: list[tuple[ToolCall, dict[str, Any]]]) -> None: ...

    def add_user(self, text: str) -> None: ...

    async def close(self) -> None: ...


def llm_error(
    kind: Literal["auth", "rate_limit", "unreachable", "model", "other"], status: int | None
) -> AppError:
    """Lỗi hiển thị trong khung chat. Không kèm nội dung lỗi của hãng: có hãng nhắc lại một phần API key."""
    code, message, http = {
        "auth": ("llm_auth", "API key không đúng hoặc không có quyền dùng model này", 400),
        "rate_limit": (
            "llm_rate_limited",
            "Hãng AI báo hết lượt hoặc hết tiền trong tài khoản; thử lại sau",
            429,
        ),
        "unreachable": ("llm_unreachable", "Không kết nối được tới hãng AI; kiểm tra mạng", 502),
        "model": ("llm_model_not_found", "Hãng AI không có model này với API key đang dùng", 400),
        "other": ("llm_error", "Hãng AI báo lỗi; thử lại sau", 502),
    }[kind]
    return AppError(code, message, status=http, details={"status": status} if status else None)


def error_for_status(status: int | None) -> AppError:
    if status in (401, 403):
        return llm_error("auth", status)
    if status in (402, 429):
        return llm_error("rate_limit", status)
    if status == 404:
        return llm_error("model", status)
    return llm_error("other", status)


def cost_usd(model: ChatModel, usage: Usage) -> float:
    long = model.long_over is not None and usage.input_tokens > model.long_over
    fin, fout = (model.long_input_factor, model.long_output_factor) if long else (1.0, 1.0)
    plain = max(0, usage.input_tokens - usage.cached_tokens - usage.cache_write_tokens)
    total_in = (
        plain * model.input
        + usage.cached_tokens * model.cached
        + usage.cache_write_tokens * model.cache_write
    )
    return (total_in * fin + usage.output_tokens * model.output * fout) / 1_000_000
