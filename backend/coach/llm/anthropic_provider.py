"""Adapter Claude (SDK ``anthropic``, Messages API)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from backend.coach.llm.base import ChatRequest, Stop, ToolCall, Turn, Usage, error_for_status, llm_error

_STOPS: dict[str, Stop] = {
    "end_turn": "end",
    "stop_sequence": "end",
    "tool_use": "tools",
    "refusal": "refusal",
}


@contextmanager
def _errors() -> Iterator[None]:
    import anthropic

    try:
        yield
    except anthropic.APIConnectionError as exc:  # gồm cả hết giờ chờ
        raise llm_error("unreachable", None) from exc
    except anthropic.APIStatusError as exc:
        raise error_for_status(exc.status_code) from exc


def _client(key: str, timeout_s: float, base_url: str | None) -> Any:
    import anthropic

    return anthropic.AsyncAnthropic(api_key=key, timeout=timeout_s, base_url=base_url)


class AnthropicConversation:
    def __init__(self, key: str, req: ChatRequest, base_url: str | None = None) -> None:
        self._client = _client(key, req.timeout_s, base_url)
        self._messages: list[dict[str, Any]] = [{"role": r, "content": t} for r, t in req.history]
        self._messages.append({"role": "user", "content": req.question})
        self._params: dict[str, Any] = {
            "model": req.model,
            "max_tokens": req.max_output_tokens,
            # Mốc cache sau quy tắc: phần công cụ + quy tắc giống nhau ở mọi câu hỏi.
            "system": [{"type": "text", "text": req.system, "cache_control": {"type": "ephemeral"}}],
            "tools": req.tools,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": req.effort},
            "cache_control": {"type": "ephemeral"},  # mốc tự động ở cuối, cho các lượt gọi công cụ tiếp theo
        }

    async def step(self) -> Turn:
        with _errors():
            async with self._client.messages.stream(messages=self._messages, **self._params) as stream:
                msg = await stream.get_final_message()
        self._messages.append({"role": "assistant", "content": msg.content})
        u = msg.usage
        read, write = u.cache_read_input_tokens or 0, u.cache_creation_input_tokens or 0
        stop = _STOPS.get(msg.stop_reason or "", "max_tokens")
        return Turn(
            stop=stop,
            text="".join(b.text for b in msg.content if b.type == "text"),
            usage=Usage(u.input_tokens + read + write, read, write, u.output_tokens),
            calls=[ToolCall(b.id, b.name, dict(b.input)) for b in msg.content if b.type == "tool_use"]
            if stop == "tools"
            else [],
        )

    def add_tool_results(self, results: list[tuple[ToolCall, dict[str, Any]]]) -> None:
        blocks = [
            {
                "type": "tool_result",
                "tool_use_id": call.id,
                "content": json.dumps(result, ensure_ascii=False, separators=(",", ":")),
                "is_error": "error" in result,
            }
            for call, result in results
        ]
        self._messages.append({"role": "user", "content": blocks})

    def add_user(self, text: str) -> None:
        self._messages.append({"role": "user", "content": text})

    async def close(self) -> None:
        await self._client.close()


async def check_key(key: str, model: str, timeout_s: float, base_url: str | None = None) -> None:
    """Kiểm tra key và quyền dùng model mà không tốn token (chỉ đọc thông tin model)."""
    client = _client(key, timeout_s, base_url)
    try:
        with _errors():
            await client.models.retrieve(model)
    finally:
        await client.close()
