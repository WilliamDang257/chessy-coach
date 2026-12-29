# Giấy phép thành phần đi kèm

ChessCoach phát hành theo GPL-3.0-or-later (toàn văn: `LICENSE` ở gốc repo) vì liên kết python-chess
và phân phối kèm Stockfish. Mã nguồn tương ứng với mỗi bản phát hành: tag cùng tên trên
https://github.com/WilliamDang257/chessy-coach.

Giấy phép đầy đủ của từng thư viện Python và JavaScript được gom vào `THIRD_PARTY_NOTICES.txt` lúc
đóng gói (`packaging/build.ps1`).

| Thành phần | Giấy phép | Văn bản / nguồn |
| --- | --- | --- |
| Stockfish 19 (`assets/stockfish/stockfish.exe`, bản `stockfish-windows-x86-64-universal`) | GPL-3.0 | `stockfish-GPL-3.0.txt`; mã nguồn đúng phiên bản: https://github.com/official-stockfish/Stockfish/tree/sf_19 |
| python-chess | GPL-3.0-or-later | https://github.com/niklasf/python-chess |
| Python runtime | PSF-2.0 | trong `THIRD_PARTY_NOTICES.txt` |
| PyInstaller bootloader | GPL-2.0 kèm ngoại lệ bootloader | https://github.com/pyinstaller/pyinstaller |
| FastAPI, Starlette, uvicorn, pydantic, httpx, keyring, websockets, pywebview, pythonnet, mcp, fsrs và phụ thuộc | MIT / BSD / Apache-2.0 | `THIRD_PARTY_NOTICES.txt` |
| React, react-chessboard, chess.js, i18next và phụ thuộc | MIT / BSD / ISC | `THIRD_PARTY_NOTICES.txt` |
| lichess-org/chess-openings (`assets/chess-openings`) | CC0-1.0 | `assets/chess-openings/SOURCE.md` |
| Lichess Open Database (nguồn của `assets/benchmarks.sqlite`) và Lichess puzzle database (tải khi dùng) | CC0-1.0 | https://database.lichess.org |
| Bài học Study (`assets/study`) | GPL-3.0-or-later (soạn cho dự án) | đáp án kiểm bằng Lichess Tablebase (Syzygy), Stockfish và lichess-org/chess-openings |

Microsoft Edge WebView2 Runtime không đi kèm bản đóng gói; app dùng bản có sẵn trên Windows.
