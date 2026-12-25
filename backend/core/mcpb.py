"""Gói ``.mcpb`` cài MCP server của ChessCoach vào Claude Desktop bằng một cú bấm đúp.

Gói chỉ chứa ``manifest.json`` trỏ tới ``chesscoach-mcp`` của bản app đang cài (không đóng kèm file chạy):
nặng vài KB,
và app cập nhật thì Claude Desktop dùng ngay bản mới, không phải cài lại gói. Vì đường dẫn khác nhau ở mỗi
máy, app tự
tạo gói thay vì phát hành sẵn. Đặc tả: https://github.com/modelcontextprotocol/mcpb/blob/main/MANIFEST.md
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

from backend import __version__
from backend.core.paths import mcp_launch

log = logging.getLogger(__name__)
BUNDLE_NAME = "ChessCoach.mcpb"
ENTRY_POINT = (
    "server/README.txt"  # manifest bắt buộc có entry_point; file chạy thật nằm trong thư mục cài app
)


def manifest(launch: dict[str, Any], tools: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "manifest_version": "0.3",
        "name": "chesscoach",
        "display_name": "ChessCoach",
        "version": __version__,
        "description": "Your analysed games, engine lines and training data from the ChessCoach app",
        "long_description": "Requires the ChessCoach desktop app. Open ChessCoach before asking Claude.",
        "author": {"name": "ChessCoach"},
        "license": "GPL-3.0-or-later",
        "server": {
            "type": "binary",
            "entry_point": ENTRY_POINT,
            "mcp_config": {
                "command": launch["command"],
                "args": launch.get("args", []),
                "env": launch.get("env", {}),
            },
        },
        "tools": [{"name": t["name"], "description": t["description"]} for t in tools],
        "compatibility": {"platforms": [sys.platform]},
    }


def write_bundle(data_dir: Path, tools: list[dict[str, Any]]) -> Path:
    launch = mcp_launch(data_dir)
    path = data_dir / "claude" / BUNDLE_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr("manifest.json", json.dumps(manifest(launch, tools), ensure_ascii=False, indent=2))
        bundle.writestr(
            ENTRY_POINT, f"The MCP server is part of the installed ChessCoach app:\n{launch['command']}\n"
        )
    return path


def open_bundle(path: Path) -> bool:
    """Mở bằng ứng dụng nhận đuôi .mcpb; False khi máy chưa có ứng dụng nào nhận."""
    try:
        if sys.platform == "win32":
            os.startfile(path)
        else:
            subprocess.run(["open", str(path)], check=True, timeout=10)
    except OSError, subprocess.SubprocessError:
        log.info("mcpb_open_failed")
        return False
    return True
