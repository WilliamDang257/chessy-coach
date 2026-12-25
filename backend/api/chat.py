"""REST của chat trong app (M12) và gói cài cho Claude Desktop."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.api.common import get_ctx, require_token
from backend.coach.chat import secret_name
from backend.coach.llm.base import Provider
from backend.context import AppContext
from backend.core import mcpb

router = APIRouter(prefix="/api", dependencies=[Depends(require_token)])
Ctx = Annotated[AppContext, Depends(get_ctx)]


class ChatSettingsBody(BaseModel):
    mode: Literal["desktop", "in_app", "none"] | None = None
    provider: Provider | None = None
    model: str | None = Field(default=None, max_length=100)
    monthly_limit_usd: float | None = Field(default=None, ge=0, le=1000)


class ApiKeyBody(BaseModel):
    provider: Provider
    api_key: str = Field(max_length=500)  # "" = xóa


class AskBody(BaseModel):
    text: str = Field(max_length=100_000)  # giới hạn thật: chat.max_question_chars
    session_id: str | None = Field(default=None, max_length=64)
    ply: int | None = Field(default=None, ge=0)


@router.get("/chat/settings")
async def get_chat_settings(ctx: Ctx) -> dict[str, Any]:
    return ctx.chat.view()


@router.put("/chat/settings")
async def put_chat_settings(ctx: Ctx, body: ChatSettingsBody) -> dict[str, Any]:
    ctx.chat.update_settings(body.model_dump(exclude_none=True))
    return ctx.chat.view()


@router.put("/chat/key")
async def put_chat_key(ctx: Ctx, body: ApiKeyBody) -> dict[str, Any]:
    """Lưu API key vào kho bí mật của hệ điều hành; không trả lại key cho UI."""
    ctx.secrets.set(secret_name(body.provider), body.api_key.strip() or None)
    return ctx.chat.view()


@router.post("/chat/key/check")
async def check_chat_key(ctx: Ctx) -> dict[str, Any]:
    """Thử key với model đang chọn; chỉ đọc thông tin model nên không tốn token."""
    await ctx.chat.check_key()
    return {"ok": True}


@router.get("/games/{game_id}/chat")
async def game_chat(ctx: Ctx, game_id: int) -> dict[str, Any]:
    return ctx.chat.sessions(game_id)


@router.post("/games/{game_id}/chat")
async def ask(ctx: Ctx, game_id: int, body: AskBody) -> StreamingResponse:
    """Hỏi một câu. Trả NDJSON: ``started``, ``thinking``, ``tool``, ``checking``, rồi ``done`` hoặc
    ``error``."""
    events = ctx.chat.ask(game_id, body.text, session_id=body.session_id, ply=body.ply)

    async def lines() -> AsyncIterator[str]:
        async for event in events:
            yield json.dumps(event, ensure_ascii=False) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")


@router.post("/chat/stop")
async def stop(ctx: Ctx) -> dict[str, Any]:
    return {"stopping": ctx.chat.stop_answer()}


@router.delete("/chat/sessions/{session_id}")
async def delete_session(ctx: Ctx, session_id: str) -> dict[str, Any]:
    return {"deleted": ctx.chat.delete_session(session_id)}


@router.post("/coach/claude-extension")
async def claude_extension(ctx: Ctx, open_file: bool = True) -> dict[str, Any]:
    """Tạo ``ChessCoach.mcpb`` và mở nó: Claude Desktop hiện hộp thoại cài đặt."""
    path = mcpb.write_bundle(ctx.data_dir, ctx.tools.schemas())
    return {"path": str(path), "opened": mcpb.open_bundle(path) if open_file else False}
