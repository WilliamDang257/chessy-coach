"""MCP server (mcp_server): proxy tới /api/tools, mẫu câu lệnh, lỗi app_not_running."""

import json
import socket
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mcp import Client

from backend.core.paths import RuntimeInfo, write_runtime
from backend.tests.test_api import client  # noqa: F401  (fixture)
from backend.tests.test_tools import scholar  # noqa: F401  (fixture)
from mcp_server.client import AppUnavailable, HttpApi
from mcp_server.server import Proxy, build_server, format_prompt


class TestApi:
    """Api chạy qua TestClient của FastAPI (cùng token, cùng route với app thật)."""

    __test__ = False

    def __init__(self, c: TestClient) -> None:
        self.c = c

    async def get(self, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        data: dict[str, Any] = self.c.get(f"/api{path}", params=params).json()
        return data

    async def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        resp = self.c.post(f"/api{path}", json=body)
        assert resp.status_code == 200
        data: dict[str, Any] = resp.json()
        return data


class DownApi:
    async def get(self, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        raise AppUnavailable

    async def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        raise AppUnavailable


async def test_tools_and_prompts_through_mcp_client(scholar: tuple[TestClient, int]) -> None:  # noqa: F811
    c, game_id = scholar
    proxy = Proxy(TestApi(c), "en")
    server = build_server(proxy, "instructions")
    async with Client(server) as mcp:
        tools = (await mcp.list_tools()).tools
        assert len(tools) == 17
        assert {"get_game", "explain_move", "save_session_note"} <= {t.name for t in tools}

        result = await mcp.call_tool("get_game", {"game_id": game_id})
        assert not result.is_error
        data = json.loads(result.content[0].text)  # type: ignore[union-attr]
        assert data["game_id"] == game_id

        bad = await mcp.call_tool("get_game", {"game_id": 999999})
        assert bad.is_error
        assert "error" in json.loads(bad.content[0].text)  # type: ignore[union-attr]

        prompts = (await mcp.list_prompts()).prompts
        assert "analyse_game" in {p.name for p in prompts}
        got = await mcp.get_prompt("analyse_game", {"game_id": str(game_id)})
        text = got.messages[0].content.text  # type: ignore[union-attr]
        assert f"#{game_id}" in text and "{" not in text


async def test_app_not_running_uses_packaged_catalog() -> None:
    proxy = Proxy(DownApi(), "vi")
    assert len((await proxy.list_tools()).tools) == 17
    assert (await proxy.catalog())["instructions"].startswith("[rules_version:")
    result = await proxy.call_tool("get_game", {"game_id": 1})
    assert result.is_error
    error = json.loads(result.content[0].text)["error"]  # type: ignore[union-attr]
    assert error["code"] == "app_not_running"
    assert "Hãy mở ChessCoach" in error["message"]


async def test_http_api_reads_runtime_and_detects_closed_app(tmp_path: Path) -> None:
    api = HttpApi(tmp_path, timeout_s=2)
    with pytest.raises(AppUnavailable):  # chưa có runtime.json
        await api.get("/tools")
    with socket.socket() as s:  # cổng vừa trống: app đã tắt nhưng runtime.json còn sót
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    write_runtime(tmp_path, RuntimeInfo(port, "tok", 1))
    with pytest.raises(AppUnavailable):
        await api.post("/tools/get_game", {})


def test_format_prompt_requires_arguments() -> None:
    prompt = {"text": "goal {goal_id}", "arguments": [{"name": "goal_id", "required": False}]}
    assert format_prompt(prompt, None) == "goal "
    with pytest.raises(ValueError, match="game_id"):
        format_prompt({"text": "#{game_id}", "arguments": [{"name": "game_id", "required": True}]}, {})
