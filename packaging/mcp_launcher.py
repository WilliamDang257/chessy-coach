"""Script gốc cho PyInstaller (``chesscoach-mcp.exe``, tiến trình MCP do Claude Desktop chạy qua stdio)."""

import sys

from mcp_server.server import main

if __name__ == "__main__":
    sys.exit(main())
