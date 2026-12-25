"""Chọn adapter theo hãng. SDK chỉ được nạp khi người dùng thật sự hỏi (import mất vài giây)."""

from __future__ import annotations

import asyncio
import importlib
from typing import Any

from backend.coach.llm.base import ChatRequest, Conversation, Provider

_ADAPTERS: dict[Provider, tuple[str, str]] = {
    "anthropic": ("backend.coach.llm.anthropic_provider", "AnthropicConversation"),
    "openai": ("backend.coach.llm.openai_provider", "OpenAIConversation"),
    "gemini": ("backend.coach.llm.gemini_provider", "GeminiConversation"),
}
_SDKS: dict[Provider, str] = {"anthropic": "anthropic", "openai": "openai", "gemini": "google.genai"}


async def _load(provider: Provider) -> Any:
    await asyncio.to_thread(importlib.import_module, _SDKS[provider])  # không chặn event loop
    return importlib.import_module(_ADAPTERS[provider][0])


async def open_conversation(
    provider: Provider, key: str, req: ChatRequest, base_url: str | None = None
) -> Conversation:
    module = await _load(provider)
    conversation: Conversation = getattr(module, _ADAPTERS[provider][1])(key, req, base_url)
    return conversation


async def check_key(
    provider: Provider, key: str, model: str, timeout_s: float, base_url: str | None = None
) -> None:
    module = await _load(provider)
    await module.check_key(key, model, timeout_s, base_url)
