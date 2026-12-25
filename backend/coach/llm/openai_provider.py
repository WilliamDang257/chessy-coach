"""Adapter OpenAI (SDK ``openai``, Responses API, không lưu hội thoại ở phía OpenAI)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from backend.coach.llm.base import ChatRequest, Stop, ToolCall, Turn, Usage, error_for_status, llm_error


@contextmanager
def _errors() -> Iterator[None]:
    import openai

    try:
        yield
    except openai.APIConnectionError as exc:
        raise llm_error("unreachable", None) from exc
    except openai.APIStatusError as exc:
        raise error_for_status(exc.status_code) from exc
    except openai.APIError as exc:  # sự kiện lỗi giữa luồng
        raise llm_error("other", None) from exc


def _client(key: str, timeout_s: float, base_url: str | None) -> Any:
    import openai

    return openai.AsyncOpenAI(api_key=key, timeout=timeout_s, base_url=base_url)


def _args(raw: str) -> dict[str, Any]:
    """JSON hỏng thì trả tham số lạ: registry báo ``invalid_params`` để model gọi lại."""
    try:
        value = json.loads(raw or "{}")
    except ValueError:
        return {"INVALID_JSON": raw}
    return value if isinstance(value, dict) else {"INVALID_JSON": raw}


class OpenAIConversation:
    def __init__(self, key: str, req: ChatRequest, base_url: str | None = None) -> None:
        self._client = _client(key, req.timeout_s, base_url)
        self._input: list[dict[str, Any]] = [{"role": r, "content": t} for r, t in req.history]
        self._input.append({"role": "user", "content": req.question})
        self._params: dict[str, Any] = {
            "model": req.model,
            "instructions": req.system,
            "max_output_tokens": req.max_output_tokens,
            "tools": [
                {
                    "type": "function",
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t["input_schema"],
                    "strict": False,  # schema có tham số tùy chọn; registry tự kiểm tra tham số
                }
                for t in req.tools
            ],
            "store": False,
            "include": [
                "reasoning.encrypted_content"
            ],  # không lưu ở OpenAI thì phải tự gửi lại phần suy nghĩ
            "prompt_cache_key": "chesscoach-chat",
            "stream": True,
        }

    async def step(self) -> Turn:
        final: Any = None
        with _errors():
            stream = await self._client.responses.create(input=self._input, **self._params)
            async for event in stream:
                if event.type in ("response.completed", "response.incomplete", "response.failed"):
                    final = event.response
        if final is None or final.status == "failed":
            raise llm_error("other", None)
        items = [item.model_dump(exclude_none=True, mode="json") for item in final.output]
        self._input.extend(items)
        text, refused = "", False
        for item in items:
            if item["type"] == "message":
                for part in item["content"]:
                    text += part.get("text", "")
                    refused = refused or part["type"] == "refusal"
        calls = [
            ToolCall(i["call_id"], i["name"], _args(i["arguments"]))
            for i in items
            if i["type"] == "function_call"
        ]
        stop: Stop
        if final.status == "incomplete":
            reason = final.incomplete_details.reason if final.incomplete_details else None
            stop, calls = ("refusal" if reason == "content_filter" else "max_tokens"), []
        elif refused:
            stop, calls = "refusal", []
        else:
            stop = "tools" if calls else "end"
        u = final.usage
        d = u.input_tokens_details if u else None
        usage = (
            Usage(
                u.input_tokens,
                d.cached_tokens or 0,
                getattr(d, "cache_write_tokens", 0) or 0,
                u.output_tokens,
            )
            if u and d
            else Usage()
        )
        return Turn(stop=stop, text=text, usage=usage, calls=calls)

    def add_tool_results(self, results: list[tuple[ToolCall, dict[str, Any]]]) -> None:
        self._input.extend(
            {
                "type": "function_call_output",
                "call_id": call.id,
                "output": json.dumps(result, ensure_ascii=False, separators=(",", ":")),
            }
            for call, result in results
        )

    def add_user(self, text: str) -> None:
        self._input.append({"role": "user", "content": text})

    async def close(self) -> None:
        await self._client.close()


async def check_key(key: str, model: str, timeout_s: float, base_url: str | None = None) -> None:
    client = _client(key, timeout_s, base_url)
    try:
        with _errors():
            await client.models.retrieve(model)
    finally:
        await client.close()
