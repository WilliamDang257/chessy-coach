# Giấy phép thành phần đi kèm

ChessCoach phát hành theo GPL-3.0-or-later (xem `pyproject.toml`) vì liên kết python-chess và phân phối
kèm Stockfish.

| Thành phần | Giấy phép | Văn bản |
| --- | --- | --- |
| Stockfish (`assets/stockfish/stockfish.exe`) | GPL-3.0 | `stockfish-GPL-3.0.txt`; mã nguồn: https://github.com/official-stockfish/Stockfish |
| python-chess | GPL-3.0-or-later | cùng văn bản GPL-3.0 ở `stockfish-GPL-3.0.txt`; mã nguồn: https://github.com/niklasf/python-chess |
| lichess-org/chess-openings (`assets/chess-openings`) | CC0-1.0 | `assets/chess-openings/SOURCE.md` |
| FastAPI, Starlette, uvicorn, pydantic, httpx, keyring, websockets, pywebview, pythonnet | MIT / BSD / Apache-2.0 | kèm trong từng gói (`dist-info`) trong bản đóng gói |
| React, react-chessboard, chess.js, i18next | MIT / BSD-2-Clause | kèm trong `node_modules/*/LICENSE` khi build |
