"""MCP server (M3): proxy mỏng giữa Claude Desktop (stdio) và backend của app.

- ``tools/list`` và ``prompts/list`` lấy từ ``GET /api/tools``; app chưa mở thì dùng danh mục đóng gói kèm
  (cùng phiên bản với app), để Claude vẫn thấy công cụ và nhận lỗi ``app_not_running`` khi gọi.
- ``tools/call`` chuyển nguyên tới ``POST /api/tools/{name}``; ngân sách token, cắt kết quả và ``tool_log``
  nằm ở backend (docs/technical-design.md, mục Kiến trúc tiến trình).
- Log ở ``<data_dir>/logs/mcp.log``: tên công cụ, thời gian, mã lỗi. Không ghi tham số, kết quả, token.

Chạy: ``chesscoach-mcp.exe`` (bản đóng gói) hoặc ``python -m mcp_server [--dev] [--lang en]``.
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import anyio
from mcp import types
from mcp.server import Server, ServerRequestContext
from mcp.server.stdio import stdio_server

from backend.coach.questions import Lang
from backend.coach.rules import project_instructions, prompt_list
from mcp_server.client import Api, AppUnavailable, HttpApi, not_running_error

SERVER_NAME = "chesscoach"
SERVER_VERSION = "0.1.0"
DEFAULT_TIMEOUT_S = 120.0  # explain_move/get_engine_lines có thể chờ engine; backend tự giới hạn thời gian
log = logging.getLogger("chesscoach.mcp")


def local_tool_schemas() -> list[dict[str, Any]]:
    """Danh mục đóng gói kèm (khi app chưa mở). Import trễ để lúc app mở không phải nạp cả backend."""
    from backend.tools.catalog import build_tools

    return [t.schema() for t in build_tools()]


def format_prompt(prompt: dict[str, Any], arguments: dict[str, str] | None) -> str:
    args = dict(arguments or {})
    missing = [a["name"] for a in prompt["arguments"] if a.get("required") and not args.get(a["name"])]
    if missing:
        raise ValueError(f"Thiếu tham số: {', '.join(missing)}")
    values = {a["name"]: args.get(a["name"], "") for a in prompt["arguments"]}
    text: str = prompt["text"].format(**values)
    return text


class Proxy:
    """Các handler MCP, tách khỏi transport để test gọi trực tiếp hoặc qua client trong tiến trình."""

    def __init__(self, api: Api, lang: Lang) -> None:
        self.api = api
        self.lang: Lang = lang

    async def catalog(self) -> dict[str, Any]:
        try:
            return await self.api.get("/tools", {"lang": self.lang})
        except AppUnavailable:
            return {
                "tools": local_tool_schemas(),
                "prompts": prompt_list(self.lang),
                "instructions": project_instructions(self.lang),
            }

    async def list_tools(self) -> types.ListToolsResult:
        data = await self.catalog()
        tools = [
            types.Tool(name=t["name"], description=t["description"], input_schema=t["input_schema"])
            for t in data["tools"]
        ]
        return types.ListToolsResult(tools=tools)

    async def call_tool(self, name: str, arguments: dict[str, Any] | None) -> types.CallToolResult:
        started = time.monotonic()
        try:
            result = await self.api.post(f"/tools/{name}", arguments or {})
        except AppUnavailable:
            result = not_running_error(self.lang)
        except Exception as exc:  # lỗi HTTP/JSON bất ngờ: trả về dạng lỗi chung để Claude báo lại
            log.exception("tool %s lỗi proxy", name)
            result = {"error": {"code": "proxy_error", "message": type(exc).__name__, "details": {}}}
        error = result.get("error")
        code = error.get("code") if isinstance(error, dict) else None
        log.info("tool=%s ms=%d error=%s", name, (time.monotonic() - started) * 1000, code or "-")
        text = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=text)], is_error=code is not None
        )

    async def list_prompts(self) -> types.ListPromptsResult:
        data = await self.catalog()
        prompts = [
            types.Prompt(
                name=p["name"],
                title=p.get("title"),
                description=p.get("description"),
                arguments=[
                    types.PromptArgument(
                        name=a["name"], description=a.get("description"), required=bool(a.get("required"))
                    )
                    for a in p["arguments"]
                ],
            )
            for p in data["prompts"]
        ]
        return types.ListPromptsResult(prompts=prompts)

    async def get_prompt(self, name: str, arguments: dict[str, str] | None) -> types.GetPromptResult:
        data = await self.catalog()
        prompt = next((p for p in data["prompts"] if p["name"] == name), None)
        if prompt is None:
            raise ValueError(f"Không có mẫu câu lệnh {name}")
        text = format_prompt(prompt, arguments)
        message = types.PromptMessage(role="user", content=types.TextContent(type="text", text=text))
        return types.GetPromptResult(description=prompt.get("description"), messages=[message])


def build_server(proxy: Proxy, instructions: str) -> Server[Any]:
    async def on_list_tools(
        ctx: ServerRequestContext[Any], params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return await proxy.list_tools()

    async def on_call_tool(
        ctx: ServerRequestContext[Any], params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        return await proxy.call_tool(params.name, params.arguments)

    async def on_list_prompts(
        ctx: ServerRequestContext[Any], params: types.PaginatedRequestParams | None
    ) -> types.ListPromptsResult:
        return await proxy.list_prompts()

    async def on_get_prompt(
        ctx: ServerRequestContext[Any], params: types.GetPromptRequestParams
    ) -> types.GetPromptResult:
        return await proxy.get_prompt(params.name, params.arguments)

    return Server(
        SERVER_NAME,
        version=SERVER_VERSION,
        title="ChessCoach",
        instructions=instructions,
        on_list_tools=on_list_tools,
        on_call_tool=on_call_tool,
        on_list_prompts=on_list_prompts,
        on_get_prompt=on_get_prompt,
    )


def _setup_logging(data_dir: Path) -> None:
    logs = data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(logs / "mcp.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False


async def run(data_dir: Path, lang: Lang, timeout_s: float) -> None:
    proxy = Proxy(HttpApi(data_dir, timeout_s), lang)
    instructions = (await proxy.catalog())["instructions"]
    server = build_server(proxy, instructions)
    log.info("khởi động (lang=%s)", lang)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main(argv: list[str] | None = None) -> int:
    from backend.core.paths import data_dir

    parser = argparse.ArgumentParser(prog="chesscoach-mcp", description="MCP server của ChessCoach (stdio)")
    parser.add_argument("--dev", action="store_true", help="đọc runtime.json trong .devdata")
    parser.add_argument("--lang", choices=["vi", "en"], default="vi", help="ngôn ngữ khi app chưa mở")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S, help="giây chờ mỗi lời gọi")
    args = parser.parse_args(argv)
    ddir = data_dir(args.dev)
    _setup_logging(ddir)
    anyio.run(run, ddir, args.lang, args.timeout)
    return 0
