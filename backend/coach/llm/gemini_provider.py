"""Adapter Gemini (SDK ``google-genai``)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from backend.coach.llm.base import ChatRequest, Stop, ToolCall, Turn, Usage, error_for_status, llm_error

_BLOCKED = {"SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "RECITATION"}


@contextmanager
def _errors() -> Iterator[None]:
    import httpx
    import httpx2  # SDK dùng httpx hoặc httpx2 tùy gói nào có trong máy
    from google.genai import errors

    try:
        yield
    except errors.APIError as exc:
        # Gemini báo key sai bằng 400, lý do API_KEY_INVALID nằm trong chi tiết.
        if exc.code == 400 and "API_KEY_INVALID" in str(exc.details):
            raise llm_error("auth", 400) from exc
        raise error_for_status(exc.code) from exc
    except (httpx.TransportError, httpx2.TransportError) as exc:
        raise llm_error("unreachable", None) from exc


def _client(key: str, timeout_s: float, base_url: str | None) -> Any:
    from google import genai
    from google.genai import types

    options = types.HttpOptions(timeout=int(timeout_s * 1000), base_url=base_url)
    return genai.Client(api_key=key, vertexai=False, http_options=options)


class GeminiConversation:
    def __init__(self, key: str, req: ChatRequest, base_url: str | None = None) -> None:
        from google.genai import types

        self._t = types
        self._client = _client(key, req.timeout_s, base_url)
        self._model = req.model
        self._contents: list[Any] = [
            types.Content(role="model" if r == "assistant" else "user", parts=[types.Part(text=t)])
            for r, t in req.history
        ]
        self.add_user(req.question)
        declarations = [
            types.FunctionDeclaration(
                name=t["name"], description=t["description"], parameters_json_schema=t["input_schema"]
            )
            for t in req.tools
        ]
        self._config = types.GenerateContentConfig(
            system_instruction=req.system,
            max_output_tokens=req.max_output_tokens,
            tools=[types.Tool(function_declarations=declarations)],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )

    async def step(self) -> Turn:
        parts: list[Any] = []
        usage_meta: Any = None
        finish = ""
        blocked = False
        with _errors():
            stream = await self._client.aio.models.generate_content_stream(
                model=self._model, contents=self._contents, config=self._config
            )
            async for chunk in stream:
                usage_meta = chunk.usage_metadata or usage_meta
                blocked = blocked or bool(chunk.prompt_feedback and chunk.prompt_feedback.block_reason)
                for cand in (chunk.candidates or [])[:1]:
                    parts.extend((cand.content.parts if cand.content else None) or [])
                    finish = cand.finish_reason.name if cand.finish_reason else finish
        # Giữ nguyên từng phần: thought_signature phải gửi lại đúng chỗ.
        if parts:
            self._contents.append(self._t.Content(role="model", parts=parts))
        calls = [
            ToolCall(
                p.function_call.id or p.function_call.name,
                p.function_call.name,
                dict(p.function_call.args or {}),
            )
            for p in parts
            if p.function_call
        ]
        stop: Stop
        if blocked or finish in _BLOCKED:
            stop = "refusal"
        elif finish == "STOP":
            stop = "tools" if calls else "end"
        else:
            stop = "max_tokens"
        u = usage_meta
        usage = (
            Usage(
                input_tokens=(u.prompt_token_count or 0) + (u.tool_use_prompt_token_count or 0),
                cached_tokens=u.cached_content_token_count or 0,
                output_tokens=(u.candidates_token_count or 0) + (u.thoughts_token_count or 0),
            )
            if u
            else Usage()
        )
        return Turn(
            stop=stop,
            text="".join(p.text for p in parts if p.text and not p.thought),
            usage=usage,
            calls=calls if stop == "tools" else [],
        )

    def add_tool_results(self, results: list[tuple[ToolCall, dict[str, Any]]]) -> None:
        t = self._t
        parts = [
            t.Part(
                function_response=t.FunctionResponse(
                    id=call.id if call.id != call.name else None, name=call.name, response=result
                )
            )
            for call, result in results
        ]
        self._contents.append(t.Content(role="user", parts=parts))

    def add_user(self, text: str) -> None:
        self._contents.append(self._t.Content(role="user", parts=[self._t.Part(text=text)]))

    async def close(self) -> None:
        await self._client.aio.aclose()


async def check_key(key: str, model: str, timeout_s: float, base_url: str | None = None) -> None:
    client = _client(key, timeout_s, base_url)
    try:
        with _errors():
            await client.aio.models.get(model=model)
    finally:
        await client.aio.aclose()
