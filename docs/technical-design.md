# Thiết kế kỹ thuật

Tài liệu này là tham chiếu cho lập trình: cấu trúc mã nguồn, mô hình tiến trình, schema dữ liệu, hợp đồng API và cách kiểm thử. Kiến trúc tổng thể và lý do thiết kế nằm ở `docs/Chess_coach_app_description.md` (gọi tắt: tài liệu kiến trúc); quy tắc AI coach ở `docs/coach-rules.md`.

**Thứ tự ưu tiên khi các tài liệu khác nhau:** với schema, tên cột, tên chỉ số, hợp đồng API và quy ước tính toán, tài liệu này là chuẩn; với phạm vi sản phẩm và lộ trình, tài liệu kiến trúc là chuẩn; với hành vi của AI coach, `coach-rules.md` là chuẩn. Phát hiện mâu thuẫn thì sửa tài liệu sai trong cùng commit.

## Nhật ký thay đổi

- 2026-12-31: bỏ nhãn tư duy `no_threat_check` (migration 020 chuyển sai lầm sang nhãn kế tiếp đã khớp); `GET /games` thêm bộ lọc `result`, `color`, `q` và trả `results`; `/improve` thêm `repertoire`, `repertoire_weak` có `line`, `opening`, `examples`; bài khai cuộc có `opening` (nhóm, nước đầu, kiểu thế cờ, `backend/study/openings.py`) và xếp theo nhóm; trắc nghiệm có thêm dạng `best_move`, `moves_of`, `plan`, `character`; `GET /tips/params` thêm ngưỡng ôn tập, Study, repertoire.
- 2026-12-29: thẻ ôn mới ra theo hạn mức ngày (`review.new_per_day`), `GET /training/due` và `/improve` thêm `new_waiting`; quỹ tuần luôn chừa `plan.min_puzzle_share` cho puzzle, kế hoạch 0 bài của bộ quy tắc được đề xuất lại. Gap analysis: `goals.min_samples` theo từng chỉ số, chỉ số thiếu mẫu có `insufficient_samples` thay cho `gap`/`priority`. Cửa sổ chỉ số 30 → 100 ván (`metrics.window_games`), bảng đóng gói dựng lại, bảng trong thư mục dữ liệu có cửa sổ khác bị bỏ qua; ảnh chụp chỉ số trước ngày này tính trên 30 ván nên xu hướng quanh mốc này không so thẳng được. Công cụ `verify_line` (`backend/tools/verify_line.py`). Không đổi schema.
- 2026-12-30: Study có chủ đề Middlegame, trắc nghiệm tổng hợp và tìm tọa độ (migration 019 `study_drills`, `backend/study/quiz.py`, API `/study/quiz`, `/study/drills`, cấu hình `quiz_count`, `coords_seconds`); trang Study trình bày lại.
- 2026-12-29: bài Study có ghi chú từng nước, nhánh “nếu đi khác thì sao” và chuyện bên lề kèm nguồn (`notes`, `branches`, `asides`); `verify` kiểm cả các nhánh. `benchmark_builder`: `sample --elo/--per-band`, `analyse --elo-first`.
- 2026-12-27: trang Study (migration 018): bài học `assets/study`, `backend/study/`, client Lichess Tablebase `backend/endgame/tablebase.py`, API `/study/*`, công cụ `tools/study_builder`, cấu hình `[study]`, `[tablebase]`. Xem mục Study.
- 2026-12-25: truy vấn đọc nặng chạy ngoài vòng lặp sự kiện (`backend/db/access.py`, `ctx.db.read/write`): danh sách và chi tiết ván, Cải thiện, Mục tiêu, Repertoire, Hồ sơ, hồ sơ tư duy, thẻ đến hạn, chọn puzzle, các công cụ `get_gap_analysis`, `get_progress`, `get_player_profile`, `compare_with_past`, `get_puzzles`. `plan_focus.done_count` không còn được ghi khi đọc kế hoạch.
- 2026-12-25: kho puzzle tách sang `puzzles.sqlite` (migration 017). Migration này chép kho sang file mới, bỏ khóa ngoại của `puzzle_attempts`, xóa `puzzles`, `puzzle_theme`, `settings.puzzle_store` khỏi DB chính rồi `VACUUM`. Đo trên một DB thật: DB chính từ 2,8 GB còn 52 MB, lần nâng cấp này khoảng 6 phút.
- 2026-12-25: chat trong app (M12, migration 016 `chat_messages`, `llm_usage`): `backend/coach/chat.py`, `backend/coach/llm/`, `backend/coach/validator.py`, API `/chat/*`, `/games/{id}/chat`, cấu hình `[chat]`; bản tiếng Anh của bộ quy tắc; gói `.mcpb` do app tạo (`backend/core/mcpb.py`, `POST /coach/claude-extension`).
- 2026-12-25: `accuracy` của trang Hồ sơ (`GET /profile`, `get_player_profile`) gộp theo ván như Lichess (trọng số độ biến động + trung bình điều hòa, rồi trung bình các ván) thay cho trung bình cộng mọi nước; số thấp hơn trước khoảng 10 điểm khi có blunder. Không đổi schema, không đổi `metrics_version`.
- 2026-12-25: khung chat claude.ai cạnh bàn cờ (bản desktop): trang ván có nút “Hỏi trên claude.ai” (chép câu mở đầu “Phiên hỏi đáp ván #id” rồi gọi `window.pywebview.api.open_claude()`, `frontend/src/lib/desktop.ts`; ngoài bản desktop thì mở tab mới). claude.ai cấm nhúng iframe (`X-Frame-Options: SAMEORIGIN`), nên `backend/desktop.py` (`DesktopApi`, chỉ gắn `js_api` vào cửa sổ chính) ghép một cửa sổ pywebview tới `https://claude.ai/new`: chia vùng làm việc của màn hình chứa app, bàn cờ bên trái, chat bên phải (rộng `CLAUDE_WIDTH`, tối đa 1/3 màn hình); cửa sổ chat bám theo khi cửa sổ chính di chuyển, đổi cỡ, thu nhỏ, khôi phục, phóng to (phóng to = chia lại màn hình); đóng khung chat thì cửa sổ chính trở lại vị trí, kích thước cũ; đóng app thì đóng theo. pywebview chạy `private_mode=False`, `storage_path=<data_dir>/webview` để giữ đăng nhập claude.ai. Popup đăng nhập Google/Apple của claude.ai (`LOGIN_POPUP_HOSTS`) mở trong app trên Windows để trả được kết quả về trang; popup khác vẫn sang trình duyệt mặc định. Khi máy đã kết nối thiết bị với tài khoản claude.ai, Claude trong khung này gọi được công cụ MCP của app như Claude Desktop; gói chat-pack là đường dự phòng khi chưa kết nối.
- 2026-12-25: “Ưu tiên phân tích” trên danh sách ván: `GET /games` và `GET /games/{id}` trả thêm `analysis_prioritized` (có job `analyze` đang chờ với ưu tiên người dùng). Ván “Chờ” có nút “Ưu tiên”, ván “Chưa phân tích” có nút “Phân tích”; cả hai gọi `POST /games/{id}/analyze` như khi mở ván, không phải mở ván. Ván đang chạy không bị ngắt.
- 2026-12-22: gói dữ liệu cho chat AI bất kỳ (không MCP, không API key): `GET /games/{id}/chat-pack`, `backend/coach/chat_pack.py`, hướng dẫn `backend/coach/rules/chat_pack.{vi,en}.md`, cấu hình `digest.chat_pack_moves`; trang ván có nút “Chép phân tích cho AI”, “Tải file .md”, “Chép nước này cho AI” (văn bản dựng ở `frontend/src/lib/chatPack.ts`); bản desktop bật `ALLOW_DOWNLOADS` của pywebview.
- 2026-12-23: bảng mức chuẩn có thêm blitz (chỉ từ `benchmark.time_class_band_min.blitz` = 1500 Elo Lichess; mục tiêu thấp hơn so với dải thấp nhất có sẵn); `analyse --high-first`. Trang “Mức chuẩn” (`GET /benchmarks?time_class=`): p25/trung vị/p75 mọi chỉ số theo dải của một thể thức. `analyse` tự dựng lại bảng mỗi `benchmark.publish_every` ván và khi kết thúc, xuất `benchmarks.sqlite` vào thư mục dữ liệu của app (`build` cũng xuất, trừ khi `--no-publish`); app ưu tiên bảng trong thư mục dữ liệu hơn bảng đóng gói, cho cả trang Mức chuẩn lẫn so sánh mục tiêu/hồ sơ.
- 2026-12-22: đánh dấu ván để xem lại (migration 015 `game_bookmarks`): `PUT/DELETE /games/{id}/bookmark` (`{"note"}`, giới hạn `notes.max_text_chars`); `GET /games` nhận `bookmarked=true` và mỗi ván trả `bookmark` (`{note, created_at, updated_at}` hoặc `null`), `GET /games/{id}` cũng trả `bookmark`. Danh sách ván có cột ngôi sao và bộ lọc “Chỉ ván đã đánh dấu”; trang ván có nút đánh dấu kèm ô ghi chú.
- 2026-12-22: `GET /games` nhận `exclude_time_class` (lặp được) và trả thêm `hidden`; danh sách ván có bộ lọc thể thức, mặc định ẩn bullet và ultrabullet (lưu ở localStorage của trình duyệt). Chỉ ẩn khi hiển thị: đồng bộ, chỉ số và hàng đợi phân tích không đổi.
- 2026-12-20: bản desktop chờ server tối đa 30 phút (sao lưu + migration DB lớn) và hiện thời gian chờ; cửa sổ mở lần hai chỉ vào giao diện khi phiên bản đang chạy đã nhận kết nối (trước đây báo `ERR_CONNECTION_REFUSED`).
- 2026-12-19: tương tác bàn cờ: bấm-để-đi kèm chấm ô đi hợp lệ (`board/useClickMove.ts`, dùng ở thử lại nước, Puzzle, Ôn tập; chỉ dùng luật chess.js, chấm đúng/sai vẫn theo Stockfish/lời giải), cuộn chuột trên bàn để chuyển nước, danh sách nước tự cuộn tới nước đang xem; trang Hồ sơ thêm mục tổng hợp ghi chú nước đi; `/move-notes/summary` trả thêm `min_notes`. Tài liệu mới: `docs/packaging-guide.md`, `docs/architecture-proposals.md` (đề xuất, chưa duyệt).
- 2026-12-19: ghi chú nước đi (migration 014 `move_notes`): API `/games/{id}/move-notes`, `/move-notes/summary`; `list_mistakes`, `explain_move` (theo ván) trả `user_note`; `get_player_profile` trả `move_notes`; cấu hình `[notes]`; quy tắc coach v3 (T8).
- 2026-12-19: trang “Hồ sơ” (Profile): `GET /profile`, chỉ số hiển thị `accuracy` (công thức từng nước của Lichess), phân bố chất lượng nước theo giai đoạn; cấu hình `[profile]`; `user_skills` nhận cỡ cửa sổ.
- 2026-12-19: migration 013: chỉ mục riêng phần `idx_games_metrics_window`, `idx_games_metrics_recent` (ván đã phân tích, tính chỉ số) cho cửa sổ chỉ số và hồ sơ tư duy; cache `user_skills` trong bộ nhớ, xóa khi có `game_analyzed`; `open_database` checkpoint `TRUNCATE` file WAL, `journal_size_limit` 64 MB.
- 2026-12-19: nạp kho puzzle qua thư mục làm việc `puzzle_import/` (tải về đĩa có tải tiếp, `stage.db`, sắp xếp, gộp theo khúc), chạy tiếp khi mở lại app; cấu hình `puzzles.merge_chunk`, `batch_size` 50000; `/puzzles/status` thêm `paused`, `importing.stage` có `sort`, `merge`.
- 2026-12-19: giao diện: thanh điều hướng bên trái, giao diện tối, màu ô cờ dùng chung (`board/theme.ts`); trang ván cố định theo chiều cao màn hình (bàn cờ luôn hiện, cột bên cuộn riêng); thử lại nước đi hiện quân trên bàn (nước sai tự trả về sau 1,2 s); mã ván hiện trên danh sách, tiêu đề ván và mục Hỏi Claude.
- 2026-12-18: tiến trình dựng bảng mức chuẩn trong Cài đặt: `benchmark_progress.json`, `GET /benchmark/status`, cấu hình `benchmark.progress_stale_min`.
- 2026-12-18: `GET /games/{id}/explain` trả định dạng `explain_move` (bỏ định dạng giai đoạn 2); sự kiện mới `unstoppable_pawn`, `unstoppable_pawn_lost`, `passed_pawn_advanced` (luật ô vuông khi chỉ còn vua và tốt); `capture` và `moves_into_attack` có `by` (quân ăn lại rẻ nhất) khi trao đổi thiệt; bỏ sự kiện `defends` khi nước đi tự thiệt quân.
- 2026-12-18: hồ sơ tư duy, phản hồi nhãn, chế độ luyện tư duy (migration 012 `mindset_drills`), coach_prefs chỉnh trong Cài đặt; cấu hình `mindset.profile_games`, `profile_min_count`, `drill_weight`.
- 2026-12-18: migration 011: chỉ mục phủ `idx_puzzles_pick` thay `idx_puzzles_rating`; `puzzle_theme` mang sẵn `rating`, `popularity`, `nb_plays` (khóa chính mới) để chọn puzzle không phải tra từng dòng trên kho ~6 triệu bài.
- 2026-12-18: trọng tâm tuần (migration 010 tạo `plans`, `plan_focus`; thêm `created_at`, `updated_at`, UNIQUE(`plan_id`, `rank`)): curriculum, bộ chọn quy tắc có dự phòng theo sai lầm thật, `save_plan`/`get_progress` hoạt động, API `/goals/{id}/plan`, `/goals/{id}/progress`, `/improve`; cấu hình `[plan]`; trang ván nhận `#/games/{id}?ply=`.
- 2026-12-18: repertoire suy ra từ ván (migration 009): thêm cột `ply`, `wp_drop`, `best_uci`, chỉ mục duy nhất `idx_cards_repertoire`; thẻ ôn khai cuộc chỉ cho nút yếu hoặc ghim; `lookup_knowledge` trả `in_repertoire` và `repertoire`; API `/repertoire`.
- 2026-12-18: thêm hợp đồng công cụ MCP `explain_move` (mẫu giải thích một nước, rules v2); ví dụ `presentation` theo định dạng mới.
- 2026-12-18: `explain_move` khớp code: sự kiện dùng khóa `type` như `features.py` (ví dụ cũ dùng `fact`), `mindset.evidence` có cấu trúc, thêm biến thể `theory`/`opponent`, tầng kế hoạch và nguyên tắc theo quy tắc.
- 2026-12-18: MCP server (`mcp_server`, SDK `mcp` 2.3): khi app chưa mở vẫn công bố danh mục đóng gói kèm, lời gọi trả `app_not_running`; đóng gói thêm `chesscoach-mcp.exe` dùng chung `_internal` với app.
- 2026-12-18: thẻ ôn FSRS (migration 008, `backend/profile/cards.py`): thêm cột `fen`, `game_id`, `ply`, `puzzle_id`, `state`, `step`, `last_review`, `suspended`, `created_at` (thay `epd`), bảng `card_reviews`; `save_session_note` tạo thẻ (`cards_created`, `cards_skipped`).
- 2026-12-18: kho puzzle (migration 007): cột `puzzles.themes`, bảng `puzzle_attempts`; nạp kho chạy ở luồng riêng thay cho job `puzzle_import`; `get_puzzles` hoạt động, khoảng Elo tùy chọn.
- 2026-12-18: `GET /games/{id}/notes`; trang ván có mục Claude (nút “Hỏi về ván này”, câu hỏi gợi ý, ghi chú phiên); Cài đặt có mục Kết nối Claude Desktop.

## Cấu trúc thư mục mã nguồn

Một repo duy nhất (monorepo) gồm backend Python, MCP server, frontend React và công cụ phía nhà phát triển. Mỗi module M1–M12 là một package riêng; các package chỉ gọi nhau qua interface khai báo trong `service.py`, không truy cập bảng dữ liệu của nhau trực tiếp.

```text
chesscoach/
├─ backend/                     # Python 3.15, một tiến trình
│  ├─ app.py                     # khởi tạo FastAPI, pywebview, vòng đời
│  ├─ api/                       # M2: router REST/WebSocket, auth token local
│  ├─ core/                      # cấu hình, DB session, event bus, job queue, logging
│  ├─ tools/                     # tool registry: 17 công cụ + ngân sách token + ghi tool_log
│  │                              #   (dùng chung cho M3 qua POST /tools/{name} và cho M12)
│  ├─ engine/                    # M4: pool Stockfish, phân tích, game digest
│  ├─ openings/                  # M5: cây khai cuộc, repertoire, Explorer client,
│  │                              #     profiles.py, compare.py, verify_line.py
│  ├─ tactics/                   # M6: nhận diện motif, puzzle, nhận xét theo mẫu,
│  │                              #     features.py (đặc trưng thế cờ), explain.py (5 tầng), mindset.py
│  ├─ knowledge/                 # M7 + cổng lookup_knowledge + pipeline nạp
│  ├─ sync/                      # M8: GameSource, adapter chesscom.py, lichess.py
│  ├─ puzzles/                   # M6/M9: kho puzzle Lichess, chọn bài, Elo Glicko-2 theo nhóm chủ đề
│  ├─ profile/                   # M9: hồ sơ, FSRS (cards.py), ghi chú phiên
│  ├─ endgame/                   # M10: client Lichess Tablebase
│  ├─ study/                     # trang Study: nội dung, chấm bài, điểm, tín hiệu từ Hồ sơ, gợi ý
│  ├─ goals/                     # M11: chỉ số, mức chuẩn, gap, kế hoạch, bài tập
│  ├─ coach/                     # M12: LLMProvider + adapter anthropic/openai/gemini,
│  │                              #      rules/ (coach_rules.*.md, project_instructions.*.md, chat_pack.*.md), validator.py,
│  │                              #      chat_pack.py (gói dữ liệu ván cho chat AI bất kỳ)
│  ├─ db/
│  │  ├─ schema.sql              # schema đầy đủ phiên bản hiện tại
│  │  ├─ migrations/             # 001_init.sql, 002_…sql
│  │  └─ store_migrations/       # kho puzzle (puzzles.sqlite)
│  └─ tests/
├─ mcp_server/                  # M3: tiến trình riêng, stdio
│  ├─ server.py                  # công bố schema công cụ + prompts (lấy từ GET /tools; app chưa mở thì dùng danh mục đóng gói kèm)
│  └─ client.py                  # đọc runtime.json mỗi lần gọi, chuyển tới POST /tools/{name}; không tự cắt kết quả
├─ frontend/                    # M1: React + TypeScript, Vite
│  └─ src/{board,analysis,games,goals,improve,openings,training,chat,settings,tips,i18n}/
├─ assets/                      # stockfish(.exe), chess-openings, benchmarks.sqlite, study (bài học)
├─ tools/
│  ├─ study_builder/             # kiểm đáp án, xem trước, đánh dấu đã duyệt bài Study
│  └─ benchmark_builder/         # chạy phía nhà phát triển, tạo benchmarks.sqlite (mức chuẩn + hồ sơ khai cuộc)
├─ docs/                        # Chess_coach_app_description.md, technical-design.md, coach-rules.md
├─ packaging/                   # PyInstaller spec, Inno Setup script, build_macos.sh
├─ LICENSES/                    # GPLv3 (Stockfish, python-chess), CC0 (dữ liệu Lichess)
└─ pyproject.toml
```

**Thư viện chính:** `fastapi`, `uvicorn`, `pywebview`, `chess` (python-chess), `httpx`, `py-fsrs`, `keyring`, `sqlite-vec`, `sentence-transformers`, `mcp` (Python MCP SDK), `anthropic`, `openai`, `google-genai` (chỉ nạp khi bật M12), `pytest`.

**Phiên bản Python:** 3.15. Trước mỗi giai đoạn, kiểm tra các thư viện của giai đoạn đó đã có wheel cho 3.15 trên Windows (đặc biệt `pywebview`/`pythonnet`, PyInstaller, `sqlite-vec`, `sentence-transformers`/`torch` hoặc `fastembed`/`onnxruntime`). Thư viện nào chưa hỗ trợ thì ghi vào mục Rủi ro và chọn phương án thay thế (ví dụ `fastembed` thay `sentence-transformers`), không hạ phiên bản Python khi chưa thống nhất.

**Chạy khi phát triển:**

1. `uv sync` (hoặc `pip install -e .`) để cài backend; `npm install` trong `frontend/`; `python -m tools.fetch_assets` để tải Stockfish của hệ điều hành đang chạy vào `assets/stockfish/` (`stockfish.exe` trên Windows, `stockfish` universal trên macOS; `engine.path` không có đuôi, Windows tự thêm `.exe`).
2. Backend: `python -m backend.app --dev` (cổng cố định 8765, dữ liệu ở `.devdata/`). Đặt biến môi trường `CHESSCOACH_DEV_TOKEN` để token cố định giữa các lần chạy; ở chế độ `--dev` backend in ra đường dẫn `/auth?token=...`.
3. Frontend: `npm run dev` trong `frontend/` (Vite, cổng 5173, chuyển `/api` kể cả WebSocket và `/auth` sang 8765). Mở `http://127.0.0.1:5173/auth?token=<token>` một lần để trình duyệt nhận cookie `cc_token`, sau đó dùng `http://127.0.0.1:5173/`.
4. `npm run build` xuất giao diện vào `backend/ui/` (không commit); backend phục vụ thư mục này khi chạy không qua Vite và khi đóng gói.
5. Thử MCP server độc lập bằng MCP Inspector; trong Claude Desktop trỏ `command` tới `<repo>\\.venv\\Scripts\\python.exe` với `args: ["-m", "mcp_server", "--dev"]` (`--dev` đọc `runtime.json` trong `.devdata`; `--lang en` chọn ngôn ngữ mẫu câu lệnh khi app chưa mở). Bản đóng gói: `dist\\ChessCoach\\chesscoach-mcp.exe`, cùng thư mục `_internal` với app. Khi app chưa mở, `tools/list` vẫn trả danh mục đóng gói kèm và mọi lời gọi trả lỗi `app_not_running`; app mở lại (cổng, token mới) thì lời gọi kế tiếp tự nhận `runtime.json` mới.
6. `pytest` cho backend; `npm test`, `npm run lint`, `npm run typecheck` cho frontend.
7. Đóng gói: `pip install -e .[package]` rồi `powershell -ExecutionPolicy Bypass -File packaging/build.ps1` (build frontend, PyInstaller `--onedir` → `dist/ChessCoach/ChessCoach.exe`, cổng ngẫu nhiên, cửa sổ pywebview). `packaging/installer.iss` tạo trình cài (lối tắt Start Menu và Desktop). macOS: `bash packaging/build_macos.sh` trên máy Mac → `dist/ChessCoach.app` (bundle ký ad-hoc, `chesscoach-mcp` trong `Contents/MacOS`) và `dist/ChessCoach-macOS-<phiên bản>.dmg`; GitHub Actions (`.github/workflows/release-macos.yml`) chạy bước này khi có Release mới rồi đính kèm dmg. Thư mục dữ liệu: `%LOCALAPPDATA%\ChessCoach` (Windows), `~/Library/Application Support/ChessCoach` (macOS). Chạy thử bản desktop từ mã nguồn: `python -m backend.desktop`.

## Mô hình tiến trình và luồng

&#91;embedded content: Mô hình tiến trình · 4 tiến trình, 1 file dữ liệu\]

Mọi thao tác ghi dữ liệu đi qua tiến trình `ChessCoach.exe`; MCP server và UI đều là client của cùng một API, nên không có xung đột ghi.

| Thành phần | Kiểu chạy | Ghi chú |
| --- | --- | --- |
| FastAPI + Uvicorn | Một vòng lặp asyncio trong tiến trình chính | Handler không chặn: gọi Stockfish qua `chess.engine` bản async, gọi mạng qua `httpx.AsyncClient`. Truy vấn ngắn và lệnh ghi dùng một kết nối trên vòng lặp (`ctx.conn`); truy vấn đọc nặng qua `ctx.db.read` (3 luồng, mỗi luồng một kết nối chỉ đọc); việc tính lâu rồi ghi ít qua `ctx.db.write` (một luồng, lần lượt) |
| Stockfish A (trực tiếp) | Tiến trình con, giao thức UCI | Phục vụ bảng phân tích và câu hỏi từ Claude. Mỗi yêu cầu mới hủy phân tích đang chạy của thế cờ cũ; 2–4 luồng |
| Stockfish B (nền) | Tiến trình con, giao thức UCI | Phân tích ván đã đồng bộ, tạo game digest. Tạm dừng khi Stockfish A bận hoặc máy chạy pin; số luồng = số nhân − 2 |
| Job worker | Hai task asyncio cùng đọc hàng đợi `jobs` trong SQLite, mỗi task một làn: làn đồng bộ chỉ chạy `sync`, làn chính chạy mọi loại còn lại | Việc nền (`jobs.kind`): `sync`, `analyze`, `metrics`, `digest`, `repertoire`, `weekly_reminder`. `sync` chỉ chờ mạng nên có làn riêng: “Đồng bộ ngay” chạy ngay cả khi một ván đang phân tích (mỗi ván có thể mất nhiều phút). Mọi transaction SQLite là đồng bộ (không `await` giữa `BEGIN` và `COMMIT`), nên hai làn dùng chung một kết nối an toàn. Nạp kho puzzle chạy ở luồng riêng, không qua hàng đợi. Không có việc chia bài theo ngày. Hàng đợi lưu trong DB nên không mất việc khi tắt app |
| Event bus | Trong tiến trình (pub/sub asyncio) | `game_synced` (ván nhập tay) → xếp việc phân tích; `sync_finished` → xếp phân tích N ván gần nhất; `game_analyzed` → cập nhật chỉ số, hồ sơ, digest; `task_done` → cập nhật kế hoạch và Elo puzzle |
| chesscoach-mcp.exe | Tiến trình do Claude Desktop khởi chạy, stdio | Proxy mỏng, không giữ dữ liệu: đọc `runtime.json` để lấy cổng và token, chuyển lời gọi tới `POST /tools/{name}`. Ngân sách token, cắt kết quả và ghi `tool_log` nằm ở tool registry trong backend, nên M3 và M12 luôn nhận kết quả giống hệt |

**Vòng đời app:**

1. Khởi động: mở DB, chạy migration còn thiếu, chọn cổng ngẫu nhiên, sinh token, ghi `runtime.json`, khởi động hai tiến trình Stockfish, mở cửa sổ WebView2.
2. Khi đang chạy: xếp việc đồng bộ khi mở app và mỗi 6 giờ; mỗi làn job worker xử lý tuần tự theo độ ưu tiên (làn đồng bộ chạy song song với làn chính).
3. Khi tắt: dừng cả hai làn job worker sau việc đang làm (việc dở dang được đánh dấu chạy lại), gửi `quit` cho Stockfish, xóa `runtime.json`.
4. Chỉ cho phép một phiên bản app chạy cùng lúc (khóa file); mở lần hai chỉ đưa cửa sổ đang có lên trước.

## Schema SQLite chi tiết

Một file `chesscoach.db` ở chế độ WAL (cho phép đọc trong lúc ghi), bật `foreign_keys`. Thời gian lưu dạng ISO 8601 UTC; FEN lưu dạng EPD (bỏ hai số đếm nước cuối) để so khớp vị trí. Bảng mức chuẩn nằm trong file riêng `benchmarks.sqlite` (chỉ đọc, đóng gói sẵn), gắn vào bằng `ATTACH`.

### Quan hệ giữa các bảng chính

```mermaid
erDiagram
  games ||--o{ move_analysis : "có"
  games ||--o| game_digests : "có"
  games ||--o{ mistakes : "có"
  games ||--o{ session_notes : "có"
  games ||--o| game_bookmarks : "được đánh dấu"
  games ||--o{ chat_messages : "có"
  mistakes ||--o| review_cards : "tạo"
  repertoire ||--o| review_cards : "tạo"
  goals ||--o{ plans : "có"
  plans ||--o{ plan_focus : "gồm"
  puzzles ||--o{ puzzle_theme : "gắn"
  puzzles ||--o{ puzzle_attempts : "được giải"
  puzzle_attempts }o--|| theme_ratings : "cập nhật"
```

`skill_snapshots` không thuộc riêng mục tiêu nào (chỉ số đo chung cho người dùng). Mục tiêu tham chiếu ảnh chụp ban đầu qua `goals.baseline_at` = `skill_snapshots.taken_at`.

### DDL các bảng cốt lõi

```sql
CREATE TABLE games (
  id               INTEGER PRIMARY KEY,
  platform         TEXT NOT NULL CHECK (platform IN ('chesscom','lichess','local')),
  platform_game_id TEXT,
  source           TEXT NOT NULL CHECK (source IN ('sync','import')),
  fingerprint      TEXT,                   -- sha1 cho PGN không có ID
  pgn              TEXT NOT NULL,
  played_at        TEXT NOT NULL,
  time_class       TEXT NOT NULL,          -- bullet/blitz/rapid/classical/daily
  color            TEXT NOT NULL CHECK (color IN ('white','black')),
  result           TEXT NOT NULL CHECK (result IN ('win','loss','draw')),
  termination      TEXT,                   -- checkmate/resign/timeout/agreement...
  eco              TEXT,
  user_elo         INTEGER,
  opp_elo          INTEGER,
  platform_eval    TEXT,                   -- JSON, chỉ tham khảo
  counts_for_metrics INTEGER NOT NULL DEFAULT 1,  -- 0: bullet, daily, < 10 nước
  left_theory_ply  INTEGER,
  analysis_status  TEXT NOT NULL DEFAULT 'pending',
  UNIQUE (platform, platform_game_id)
);
CREATE UNIQUE INDEX idx_games_fp ON games(fingerprint) WHERE fingerprint IS NOT NULL;
CREATE INDEX idx_games_played ON games(played_at DESC);
CREATE INDEX idx_games_eco ON games(eco);
-- 013: ván đã phân tích và được tính chỉ số (cửa sổ chỉ số, hồ sơ tư duy) không phải quét cả bảng
CREATE INDEX idx_games_metrics_window ON games(time_class, platform, played_at DESC, id DESC)
  WHERE counts_for_metrics = 1 AND analysis_status = 'done';
CREATE INDEX idx_games_metrics_recent ON games(played_at DESC)
  WHERE counts_for_metrics = 1 AND analysis_status = 'done';

CREATE TABLE move_analysis (
  game_id        INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
  ply            INTEGER NOT NULL,
  is_user_move   INTEGER NOT NULL,
  phase          TEXT NOT NULL CHECK (phase IN ('opening','middlegame','endgame')),
  epd_before     TEXT NOT NULL,
  move_uci       TEXT NOT NULL,
  best_uci       TEXT NOT NULL,
  cp_best        INTEGER, mate_best INTEGER,      -- điểm nước tốt nhất (góc nhìn bên đi)
  cp_second      INTEGER, mate_second INTEGER,    -- nước tốt thứ hai (MultiPV=2)
  cp_played      INTEGER, mate_played INTEGER,    -- nước đã đi
  wp_best        REAL NOT NULL,                   -- xác suất thắng 0..100
  wp_second      REAL,
  wp_played      REAL NOT NULL,
  wp_drop        REAL NOT NULL,                   -- wp_best - wp_played
  class          TEXT NOT NULL,                   -- best/good/inaccuracy/mistake/blunder
  missed_tactic  INTEGER NOT NULL DEFAULT 0,
  motifs         TEXT,                            -- JSON, chỉ cho nước sai: {best: {pv_uci, pv_san, motifs},
                                                  --   refutation: {pv_uci, pv_san, motifs} | null,
                                                  --   threat: {wp_loss, pv_uci, pv_san, motifs} | null} (đe
                                                  --   dọa của đối thủ: thế bỏ lượt; null khi đang bị chiếu;
                                                  --   thiếu khóa = phân tích bằng bản trước nhãn tư duy)
  top_lines      TEXT,                            -- JSON [{cp, mate, pv_san}] x3, chỉ cho nước sai
  clock_ms       INTEGER,
  engine_version TEXT NOT NULL,
  depth          INTEGER NOT NULL,                -- độ sâu đo chỉ số (mặc định 16)
  PRIMARY KEY (game_id, ply)
);
CREATE INDEX idx_ma_epd ON move_analysis(epd_before);

CREATE TABLE mistakes (
  id       INTEGER PRIMARY KEY,
  game_id  INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
  ply      INTEGER NOT NULL,
  phase    TEXT NOT NULL,
  eco      TEXT,
  motif    TEXT,
  kind     TEXT NOT NULL,                -- inaccuracy/mistake/blunder/missed_tactic
  mindset  TEXT,                         -- nhãn tư duy: no_blunder_check/no_cct/rushed/greedy/no_plan/let_go/time_panic/miscalculation
  mindset_confidence TEXT,               -- high/medium
  mindset_matched    TEXT,               -- JSON {nhãn: high/medium}: mọi quy tắc khớp (migration 003)
  mindset_feedback   TEXT,               -- NULL / confirm / reject / relabel
  mindset_user_label TEXT,               -- nhãn người dùng chọn lại (nếu có)
  mindset_user_note  TEXT,
  comment  TEXT,                         -- nhận xét theo mẫu, hiện ngay tại nước sai
  UNIQUE (game_id, ply)
);
CREATE INDEX idx_mistakes_motif ON mistakes(motif);

CREATE TABLE repertoire (               -- migration 009
  id          INTEGER PRIMARY KEY,
  color       TEXT NOT NULL CHECK (color IN ('white','black')),
  epd         TEXT NOT NULL,             -- thế cờ người dùng phải đi
  ply         INTEGER NOT NULL,          -- ply của nước (1 = nước đầu của Trắng), lần gặp sớm nhất
  move_uci    TEXT NOT NULL,             -- nước người dùng hay đi
  times       INTEGER NOT NULL,
  share       REAL NOT NULL,             -- tỷ lệ chọn nước này tại thế đó
  score       REAL,                      -- điểm trung bình của người dùng (thắng 1, hòa 0.5)
  engine_ok   INTEGER,                   -- 0 nếu wp_drop trung vị vượt ngưỡng inaccuracy; NULL: chưa phân tích
  wp_drop     REAL,                      -- trung vị mức giảm xác suất thắng (ván đã phân tích)
  best_uci    TEXT,                      -- nước engine hay chọn nhất khi nước quen dùng yếu
  origin      TEXT NOT NULL DEFAULT 'inferred' CHECK (origin IN ('inferred','user')),  -- user: thêm từ trang Khai cuộc
  user_status TEXT CHECK (user_status IN ('pinned','removed')),  -- NULL: theo suy luận; job repertoire không ghi đè dòng có user_status
  updated_at  TEXT NOT NULL,
  UNIQUE (color, epd)
);

CREATE TABLE review_cards (              -- migration 008
  id            INTEGER PRIMARY KEY,
  fen           TEXT NOT NULL,           -- thế cờ người ôn phải đi (FEN đầy đủ)
  answer_moves  TEXT NOT NULL,           -- JSON UCI: nước đúng (mistake/opening) hoặc cả lời giải (puzzle)
  kind          TEXT NOT NULL CHECK (kind IN ('mistake','opening','puzzle')),
  source        TEXT NOT NULL,           -- app / claude / coach
  mistake_id    INTEGER REFERENCES mistakes(id) ON DELETE SET NULL,
  game_id       INTEGER REFERENCES games(id) ON DELETE CASCADE,
  ply           INTEGER,                 -- giữ thẻ khi phân tích lại ván (mistakes bị ghi lại)
  repertoire_id INTEGER,
  puzzle_id     TEXT,
  due           TEXT NOT NULL,
  state         INTEGER NOT NULL DEFAULT 1,  -- FSRS: 1 learning, 2 review, 3 relearning
  step          INTEGER,
  stability     REAL, difficulty REAL,
  last_review   TEXT,
  reps INTEGER NOT NULL DEFAULT 0, lapses INTEGER NOT NULL DEFAULT 0,
  suspended     INTEGER NOT NULL DEFAULT 0,
  created_at    TEXT NOT NULL
);
CREATE INDEX idx_cards_due ON review_cards(suspended, due);
CREATE UNIQUE INDEX idx_cards_game_ply ON review_cards(game_id, ply) WHERE game_id IS NOT NULL;
CREATE UNIQUE INDEX idx_cards_puzzle ON review_cards(puzzle_id) WHERE puzzle_id IS NOT NULL;
CREATE UNIQUE INDEX idx_cards_repertoire ON review_cards(repertoire_id) WHERE repertoire_id IS NOT NULL;  -- migration 009
CREATE TABLE card_reviews (              -- nhật ký ôn (repertoire_recall, tối ưu FSRS sau này)
  id INTEGER PRIMARY KEY,
  card_id INTEGER NOT NULL REFERENCES review_cards(id) ON DELETE CASCADE,
  reviewed_at TEXT NOT NULL,
  rating INTEGER NOT NULL,               -- 1 again, 2 hard, 3 good, 4 easy
  correct INTEGER NOT NULL,
  seconds REAL
);
CREATE TABLE mindset_drills (            -- migration 012: kết quả chế độ luyện tư duy
  id            INTEGER PRIMARY KEY,
  card_id       INTEGER REFERENCES review_cards(id) ON DELETE SET NULL,
  game_id       INTEGER REFERENCES games(id) ON DELETE CASCADE,
  ply           INTEGER,
  drilled_at    TEXT NOT NULL,
  threat_ok     INTEGER,                 -- NULL: không chấm được
  candidates_ok INTEGER,
  move_ok       INTEGER NOT NULL,
  safety_ok     INTEGER,
  answers       TEXT NOT NULL            -- JSON (UCI)
);

CREATE TABLE move_notes (                -- migration 014: ghi chú của người dùng cho một nước của mình
  id          INTEGER PRIMARY KEY,
  game_id     INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
  ply         INTEGER NOT NULL,
  intent      TEXT CHECK (intent IN ('attack','defense','tactic','plan','development','prophylaxis',
                                     'trade','time_pressure','other')),
  confidence  TEXT CHECK (confidence IN ('sure','unsure','guess')),
  text        TEXT NOT NULL DEFAULT '',  -- tối đa notes.max_text_chars ký tự; không ghi vào log
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL,
  UNIQUE (game_id, ply)
);

CREATE TABLE goals (
  id               INTEGER PRIMARY KEY,
  target_elo       INTEGER NOT NULL,
  platform         TEXT NOT NULL,
  time_class       TEXT NOT NULL,
  deadline         TEXT NOT NULL,
  minutes_per_week INTEGER NOT NULL,
  baseline_at      TEXT NOT NULL,        -- taken_at của ảnh chụp skill_snapshots lúc đặt mục tiêu
  status           TEXT NOT NULL DEFAULT 'active',
  created_via      TEXT NOT NULL,        -- app / claude
  created_at       TEXT NOT NULL
);

CREATE TABLE plans (                     -- migration 010
  id         INTEGER PRIMARY KEY,
  goal_id    INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
  week_start TEXT NOT NULL,              -- YYYY-MM-DD, thứ Hai (giờ máy)
  author     TEXT NOT NULL,              -- rules / claude / app
  note       TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE (goal_id, week_start)
);
CREATE TABLE plan_focus (                -- 1-3 trọng tâm mỗi tuần, không chia theo ngày
  id               INTEGER PRIMARY KEY,
  plan_id          INTEGER NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
  rank             INTEGER NOT NULL,
  metric           TEXT NOT NULL,
  phase            TEXT,                 -- opening/middlegame/endgame hoặc NULL
  puzzle_themes    TEXT NOT NULL,        -- JSON, ví dụ ["fork","middlegame"]
  suggested_count  INTEGER NOT NULL,     -- số bài gợi ý cho cả tuần
  done_count       INTEGER NOT NULL DEFAULT 0,  -- không dùng: số bài đã làm được đếm lại mỗi lần đọc
  UNIQUE (plan_id, rank)
);

CREATE TABLE skill_snapshots (           -- migration 004
  taken_at     TEXT NOT NULL,
  platform     TEXT NOT NULL,            -- chesscom/lichess/all
  time_class   TEXT NOT NULL,            -- blitz/rapid/classical: cửa sổ chỉ số tính riêng từng thể thức
  metric       TEXT NOT NULL,
  phase        TEXT NOT NULL DEFAULT 'all',
  value        REAL NOT NULL,
  low          REAL, high REAL,          -- khoảng tin cậy 80% (bootstrap theo ván)
  sample_games INTEGER NOT NULL,
  PRIMARY KEY (taken_at, platform, time_class, metric, phase)
);

CREATE TABLE puzzle_attempts (           -- migration 007
  id           INTEGER PRIMARY KEY,
  puzzle_id    TEXT NOT NULL,            -- puzzles.id trong puzzles.sqlite (migration 017)
  attempted_at TEXT NOT NULL,
  solved       INTEGER NOT NULL,          -- sai nước nào hoặc xem đáp án = 0
  seconds      REAL,
  revealed     INTEGER NOT NULL DEFAULT 0,
  source       TEXT NOT NULL DEFAULT 'app' -- app / review (thẻ ôn)
);
CREATE TABLE theme_ratings (             -- Glicko-2 theo nhóm chủ đề
  theme_group TEXT PRIMARY KEY,          -- 'overall', 'fork', 'pin', 'endgame_rook'...
  rating      REAL NOT NULL,
  rd          REAL NOT NULL,
  volatility  REAL NOT NULL,
  attempts    INTEGER NOT NULL DEFAULT 0,
  updated_at  TEXT NOT NULL
);

CREATE TABLE jobs (
  id         INTEGER PRIMARY KEY,
  kind       TEXT NOT NULL,              -- sync/analyze/metrics/digest/repertoire/puzzle_import/weekly_reminder
  payload    TEXT NOT NULL,              -- JSON
  dedupe_key TEXT,
  priority   INTEGER NOT NULL DEFAULT 5,
  status     TEXT NOT NULL DEFAULT 'queued',
  attempts   INTEGER NOT NULL DEFAULT 0,
  run_after  TEXT,
  last_error TEXT
);
CREATE INDEX idx_jobs_queue ON jobs(status, priority, id);
CREATE UNIQUE INDEX idx_jobs_dedupe ON jobs(dedupe_key) WHERE status IN ('queued','running');

-- Trong benchmarks.sqlite (chỉ đọc, đi kèm bộ cài):
CREATE TABLE benchmarks (
  source          TEXT NOT NULL,         -- 'lichess-db-YYYY-MM'
  band            TEXT NOT NULL,         -- '1500-1600'
  time_class      TEXT NOT NULL,         -- blitz (dải từ benchmark.time_class_band_min) / rapid / classical
  metric          TEXT NOT NULL,         -- mã chỉ số, xem "Danh mục chỉ số"
  phase           TEXT NOT NULL DEFAULT 'all',
  p25 REAL, median REAL NOT NULL, p75 REAL,
  n_games         INTEGER NOT NULL,
  engine_version  TEXT NOT NULL,
  depth           INTEGER NOT NULL,
  metrics_version INTEGER NOT NULL,
  PRIMARY KEY (band, time_class, metric, phase)
);
-- App chỉ dùng bảng mức chuẩn khi engine_version, depth, metrics_version khớp cấu hình hiện tại;
-- không khớp thì gap analysis trả insufficient_data kèm lý do benchmark_mismatch.

CREATE TABLE opening_profiles (
  family        TEXT NOT NULL,           -- tên họ khai cuộc, ví dụ 'Caro-Kann Defense'
  eco_range     TEXT NOT NULL,           -- ví dụ 'B10-B19'
  band          TEXT NOT NULL,           -- dải Elo hoặc 'all'
  games         INTEGER NOT NULL,
  white_win REAL, draw REAL, black_win REAL,
  structures    TEXT,                    -- JSON top 3 cấu trúc tốt ở nước 12 + tỷ lệ + kết quả
  castling      TEXT,                    -- JSON tỷ lệ các kiểu nhập thành
  pawn_breaks   TEXT,                    -- JSON nước phá tốt + tần suất
  avg_length    REAL, early_finish REAL, endgame_rate REAL,
  theory_branches_white INTEGER, theory_branches_black INTEGER,
  mainline_eval_cp INTEGER,
  PRIMARY KEY (family, band)
);

-- Trong chesscoach.db, tính từ kho puzzle sau khi nạp:
CREATE TABLE opening_themes (
  opening_tag TEXT NOT NULL,             -- từ cột OpeningTags của puzzle Lichess
  rating_band TEXT NOT NULL,
  theme       TEXT NOT NULL,
  share       REAL NOT NULL,             -- tỷ lệ puzzle của khai cuộc này có chủ đề đó
  PRIMARY KEY (opening_tag, rating_band, theme)
) WITHOUT ROWID;
```

**Bảng của giai đoạn 4** (`005_tools.sql`):

```sql
CREATE TABLE tool_log (
  id          INTEGER PRIMARY KEY,
  ts          TEXT NOT NULL,
  tool        TEXT NOT NULL,
  caller      TEXT NOT NULL,              -- mcp / chat / app
  est_tokens  INTEGER NOT NULL,           -- ước tính token của kết quả (sau khi cắt)
  ms          INTEGER NOT NULL,
  error_code  TEXT,                       -- NULL = thành công
  truncated   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_tool_log_tool ON tool_log(tool, ts);

CREATE TABLE game_digests (
  game_id    INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
  version    INTEGER NOT NULL,            -- DIGEST_VERSION: đổi cách tính thì tạo lại
  digest     TEXT NOT NULL,               -- JSON, không gồm suggested_questions (tính lúc đọc theo ngôn ngữ)
  created_at TEXT NOT NULL
);

CREATE TABLE session_notes (
  id               INTEGER PRIMARY KEY,
  game_id          INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
  created_at       TEXT NOT NULL,
  summary          TEXT NOT NULL,
  lessons          TEXT NOT NULL,         -- JSON ["..."]
  review_plies     TEXT NOT NULL,         -- JSON [24, 31]
  asked_questions  TEXT NOT NULL,         -- JSON ["overview", "mistake:23"]
  mindset_updates  TEXT NOT NULL,         -- JSON [{ply, label, verdict}]
  source           TEXT NOT NULL          -- claude / chat
);
CREATE INDEX idx_session_notes_game ON session_notes(game_id);
```

```sql
-- 006_explorer_cache.sql
CREATE TABLE explorer_cache (
  key        TEXT PRIMARY KEY,            -- "<db>|<fen>|<ratings>|<speeds>"
  body       TEXT NOT NULL,               -- JSON đã rút gọn
  fetched_at TEXT NOT NULL
);
```

Các bảng còn lại (`rating_history`, `game_digests`, `session_notes`, `current_view`, `chat_messages`, `llm_usage`, `opening_nodes`, `knowledge_items`, `explorer_cache`, `tablebase_cache`, `tool_log`, `puzzle_attempts`, `curriculum`, `rating_map`, `settings`) theo cùng quy ước: khóa ngoại tới `games` hoặc `goals` khi có, JSON lưu dạng `TEXT`, chỉ mục theo cột dùng để lọc. Danh sách cột của các bảng này xem bảng “Các bảng SQLite chính” trong tài liệu kiến trúc; với các bảng đã có DDL ở trên, DDL là chuẩn. Riêng `session_notes` có thêm `asked_questions` (JSON id câu hỏi gợi ý đã hỏi) và `review_plies` (JSON).

### Chat trong app (migration 016)

```sql
CREATE TABLE chat_messages (
  id          INTEGER PRIMARY KEY,
  session_id  TEXT NOT NULL,              -- một cuộc chat; mỗi ván có thể có nhiều cuộc
  game_id     INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
  role        TEXT NOT NULL,              -- user / assistant
  content     TEXT NOT NULL,
  tool_calls  TEXT NOT NULL DEFAULT '[]', -- JSON [{name, args, result}]: căn cứ của câu trả lời
  verified    INTEGER,                    -- câu trả lời: 1 = qua kiểm tra, 0 = "chưa kiểm chứng"; câu hỏi: NULL
  provider    TEXT,
  model       TEXT,
  ts          TEXT NOT NULL
);
CREATE INDEX idx_chat_messages_game ON chat_messages(game_id, id);
CREATE INDEX idx_chat_messages_session ON chat_messages(session_id, id);

CREATE TABLE llm_usage (
  id                  INTEGER PRIMARY KEY,
  ts                  TEXT NOT NULL,
  provider            TEXT NOT NULL,
  model               TEXT NOT NULL,
  input_tokens        INTEGER NOT NULL,   -- tổng đầu vào, gồm cả phần đọc và ghi cache
  cached_tokens       INTEGER NOT NULL,   -- phần đọc từ cache
  cache_write_tokens  INTEGER NOT NULL,
  output_tokens       INTEGER NOT NULL,   -- gồm cả token suy nghĩ
  cost_usd            REAL NOT NULL       -- ước tính theo bảng giá trong config lúc gọi
);
CREATE INDEX idx_llm_usage_ts ON llm_usage(ts);
```

### Study (migration 018)

Nội dung bài học không vào DB. DDL đầy đủ ở `backend/db/migrations/018_study.sql`:

- `study_attempts`: mỗi lượt trả lời (`exercise_id` = `<lesson_id>.<tên>`, `lesson_id`, `score` 0/0.5/1, `source` lesson/review, `seconds`, `detail`, `attempted_at`).
- `study_lessons`: `started_at`, `completed_at` (lần đầu làm đủ bài tập), `dismissed_until`. Trạng thái “đã vững” suy ra từ `study_attempts`, không lưu.
- `study_drills` (migration 019): mỗi lượt luyện nhanh (`kind` quiz/coords, `variant`, `correct`, `total`, `seconds`, `played_at`). Không tính vào điểm bài học.
- `study_cards`: lịch FSRS theo bài tập, tách khỏi `review_cards` vì bảng đó bắt buộc FEN và CHECK `kind`.
- `tablebase_cache`: `fen` (đồng hồ 50 nước đặt về 0), `body`, `fetched_at`; không hết hạn.

### Kho puzzle (`puzzles.sqlite`)

File riêng cạnh `chesscoach.db`, dãy migration riêng `backend/db/store_migrations/`. `connect()` gắn file này dưới tên `store`; truy vấn dùng thẳng tên bảng. Không có khóa ngoại qua hai file: `puzzle_attempts.puzzle_id` và `review_cards.puzzle_id` chỉ là mã.

```sql
CREATE TABLE puzzles (
  id            TEXT PRIMARY KEY,         -- PuzzleId của Lichess
  fen           TEXT NOT NULL,
  moves         TEXT NOT NULL,
  rating        INTEGER NOT NULL,
  rating_dev    INTEGER,
  popularity    INTEGER,
  nb_plays      INTEGER,
  themes        TEXT NOT NULL,            -- nhãn Lichess cách nhau bởi dấu cách (đọc chủ đề không cần chỉ mục phụ)
  opening_tags  TEXT
) WITHOUT ROWID;
CREATE INDEX idx_puzzles_pick ON puzzles(rating, popularity, nb_plays);  -- chỉ mục phủ
CREATE TABLE puzzle_theme (              -- mang sẵn cột lọc để lọc/xếp hạng chỉ trên khóa
  theme      TEXT NOT NULL,
  rating     INTEGER NOT NULL,
  popularity INTEGER NOT NULL,           -- COALESCE(puzzles.popularity, 0)
  nb_plays   INTEGER NOT NULL,           -- COALESCE(puzzles.nb_plays, 0)
  puzzle_id  TEXT NOT NULL,
  PRIMARY KEY (theme, rating, popularity, nb_plays, puzzle_id)
) WITHOUT ROWID;
CREATE INDEX idx_puzzle_theme_id ON puzzle_theme(puzzle_id);
CREATE TABLE store_state (               -- một dòng khi kho đã nạp xong
  id          INTEGER PRIMARY KEY CHECK (id = 1),
  count       INTEGER NOT NULL,
  imported_at TEXT NOT NULL,
  source      TEXT NOT NULL
);
```

### Migration

- Phiên bản schema lưu trong `PRAGMA user_version`.
- Mỗi thay đổi là một file `db/migrations/NNN_ten.sql`, chạy tuần tự trong một transaction lúc khởi động; lỗi thì rollback và báo người dùng, không chạy tiếp.
- Trước khi chạy migration, app sao lưu `chesscoach.db` thành `chesscoach.db.bak-<phiên bản>`. Mọi migration chạy xong thì xoá bản sao lưu của các phiên bản thấp hơn, chỉ giữ bản vừa tạo; migration lỗi thì không xoá bản nào. Kho puzzle (`puzzles.sqlite`) tải lại được nên không sao lưu.
- Bước không chạy được trong transaction (chép kho puzzle trước migration 017) nằm trong `database._BEFORE`; bị ngắt giữa chừng thì lần mở sau làm lại từ đầu.
- Khi nâng cấp Stockfish: không đổi schema, chỉ xếp việc phân tích lại cho các dòng có `engine_version` cũ.

## Quy ước tính chỉ số

Một mã nguồn duy nhất (`goals/metrics.py`) tính mọi chỉ số, dùng chung cho nhận xét trong ván, trang Mục tiêu/Cải thiện và công cụ `tools/benchmark_builder`. Nhờ vậy số của người dùng và số của bảng mức chuẩn so được với nhau. Đổi bất kỳ quy ước nào dưới đây thì phải dựng lại bảng mức chuẩn và tăng `metrics_version`.

### Đo đạc

| Quy ước | Giá trị mặc định |
| --- | --- |
| Engine | Stockfish 19, cùng bản cho người dùng và bảng mức chuẩn |
| Độ sâu đo | 16 cho mọi nước, `MultiPV=2` (cần nước tốt thứ hai để xét bỏ lỡ đòn). Độ sâu 18–22 chỉ dùng để hiển thị biến |
| Xác suất thắng | `wp(cp) = 50 + 50 × (2 / (1 + e^(−0,00368208 × cp)) − 1)`, tính từ góc nhìn bên đi; chiếu hết cho bên đi = 100, bị chiếu hết = 0 (công thức của Lichess) |
| Mức giảm | `wp_drop = wp(nước tốt nhất) − wp(nước đã đi)`, đơn vị điểm %, không âm |
| Ván được tính | Ván thật từ Chess.com, Lichess hoặc PGN nhập tay; loại bullet, daily và ván dưới 10 nước (`counts_for_metrics = 0`) |
| Cửa sổ | 100 ván gần nhất (`metrics.window_games`), dùng chung cho trang Mục tiêu, Hồ sơ và bảng mức chuẩn cùng thể thức mục tiêu; hiển thị khoảng tin cậy 80% bằng bootstrap theo ván |

### Phân loại nước

Một bộ ngưỡng, cấu hình được trong Cài đặt (đổi ngưỡng thì chỉ số và mức chuẩn được tính lại từ `move_analysis`, không cần chạy lại engine):

| Loại | Điều kiện (mặc định) |
| --- | --- |
| best | nước đã đi trùng nước tốt nhất |
| good | `wp_drop` < 5 |
| inaccuracy | 5 ≤ `wp_drop` < 10 |
| mistake | 10 ≤ `wp_drop` < 20 |
| blunder | `wp_drop` ≥ 20 |
| missed\_tactic (cờ riêng, có thể đi kèm loại trên) | `wp(tốt nhất) − wp(tốt thứ hai)` ≥ 30, nước tốt nhất không phải ăn lại quân ngay sau khi bị ăn, và người dùng không đi nước đó |

Không phạt khi thế cờ đã quyết định: nếu `wp_best` ≥ 97 và `wp_played` ≥ 90 (vẫn thắng chắc), hoặc `wp_best` ≤ 3 (đã thua chắc), nước được xếp `good`.

### Nhãn tư duy

`backend/tactics/mindset.py` gắn nhãn cho mỗi nước sai của người dùng lúc phân tích ván; ngưỡng ở mục `[mindset]` của config. Với mỗi nước sai, engine phân tích thêm một thế: thế trước nước sai nhưng như thể người dùng bỏ lượt (độ sâu đo, MultiPV 1), để tìm đe dọa của đối thủ (`motifs.threat`). Thời gian nghĩ = đồng hồ sau nước trước của cùng bên − đồng hồ sau nước này + increment; trung bình tính trên các nước của người dùng ngoài khai cuộc trong cùng ván (cần ít nhất `min_think_samples` nước).

| Nhãn | Quy tắc (mặc định) |
| --- | --- |
| time\_panic | blunder, đồng hồ sau nước < `metrics.low_time_fraction` × thời gian ban đầu |
| no\_threat\_check | bỏ lượt mất ≥ `threat_wp` (20) điểm %, và nước đầu biến phạt trùng nước đe dọa (cùng ô đích: medium) |
| miscalculation | có đe dọa như trên, biến phạt khác đe dọa (đã phản ứng nhưng chống sai), mistake/blunder; luôn medium |
| greedy | blunder là nước ăn quân |
| no\_blunder\_check | mistake/blunder, biến phạt có motif hoặc nước đi để treo quân |
| no\_cct | `missed_tactic`, nước tốt nhất là chiếu hoặc ăn quân |
| let\_go | mistake/blunder khi `wp_best` ≥ `let_go_wp` (80) |
| rushed | `wp_best − wp_second` ≥ `only_move_gap` (20) và thời gian nghĩ ≤ `rushed_ratio` (0,33) × trung bình |
| no\_plan | inaccuracy thứ `no_plan_streak` (3) liên tiếp ở trung cuộc, không có `missed_tactic`, biến phạt không có motif |

Nhãn chính là quy tắc khớp đầu tiên theo `priority`. Độ tin cậy `high` khi chỉ một quy tắc khớp và giá trị vượt ngưỡng rõ (ngoài khoảng `marginal` = 25% quanh ngưỡng); còn lại `medium`. `disabled` và `medium_only` dùng sau khi kiểm tra quy tắc bằng nhãn tay (đúng < 70%: tắt hoặc hạ mức). Chưa xét điều kiện "đe dọa do chính nước trước của đối thủ tạo ra" (cần thêm một lần gọi engine). Lưu ở `mistakes.mindset`, `mindset_confidence`; `GET /games/{id}` trả kèm trong `mistakes[]`.

Kiểm tra quy tắc trên ván thật (cổng quyết định của giai đoạn 2): `python -m backend.tools.mindset_eval report` phân tích lại các ván gần nhất chưa có nhãn tư duy, ghi `reports/m6/mindset_report.md` (20 blunder gần nhất: tầng 1–3 và nhãn, câu theo mẫu i18n của UI) và `reports/m6/mindset_sheet.csv` (50 nước sai, cột `human_label` để gắn tay: một nhãn trong danh sách trên hoặc `none`). `python -m backend.tools.mindset_eval score reports/m6/mindset_sheet.csv` tính tỷ lệ đúng của từng nhãn chính (cần ≥ 5 mẫu) và gợi ý `disabled` (< 50%) hoặc `medium_only` (50–70%). `--analysed-only`: không chạy Stockfish, chỉ dùng ván đã có nhãn tư duy. `reports/` chứa dữ liệu cá nhân, không đưa vào git.

### Chia giai đoạn ván

- **Tàn cuộc:** từ nước đầu tiên mà tổng giá trị quân không phải tốt và vua của cả hai bên ≤ 13 (H=9, X=5, T=M=3); đã vào tàn cuộc thì không quay lại.
- **Khai cuộc:** các nước đến hết nước 12, trừ khi đã vào tàn cuộc sớm hơn.
- **Trung cuộc:** phần còn lại.
- Riêng `left_theory_ply` (ply đầu tiên ra khỏi cây `chess-openings`, xem `theory_depth`) được lưu để tính “độ sâu lý thuyết”, không dùng để chia giai đoạn, nên ranh giới giống nhau cho mọi trình độ. Việc rời repertoire của người dùng được tính riêng khi so ván với repertoire (trang Cải thiện, câu hỏi gợi ý), không ghi vào cột này.

Mọi chỉ số nước đi được lưu cả bản tổng (`phase = 'all'`) và theo từng giai đoạn trong `skill_snapshots`, để trang Cải thiện nói được “bạn mất nhiều nhất ở trung cuộc”.

### Danh mục chỉ số

Mã chỉ số dưới đây là chuẩn cho `skill_snapshots.metric`, `benchmarks.metric`, `plan_focus.metric`, API và công cụ MCP. Cột “Mức chuẩn” cho biết chỉ số có tính được từ ván người khác (bảng `benchmarks`) hay mục tiêu phải lấy từ `curriculum`.

| Mã | Kỹ năng | Định nghĩa | Theo giai đoạn | `dir` | Mức chuẩn |
| --- | --- | --- | --- | --- | --- |
| `blunders_per_game` | Chiến thuật | Số nước `class = blunder` của người dùng / số ván | Có | −1 | Có |
| `missed_tactic_rate` | Chiến thuật | Số nước có `missed_tactic` mà người dùng không đi nước tốt nhất / số cơ hội `missed_tactic` | Có | −1 | Có |
| `avg_wp_drop` | Mọi giai đoạn | Trung bình `wp_drop` trên nước của người dùng | Có | −1 | Có |
| `theory_depth` | Khai cuộc | Số ply trung bình trước `left_theory_ply`, trong đó `left_theory_ply` = ply đầu tiên mà thế cờ sau nước đi không còn trong `opening_nodes` (cây `chess-openings`). Không dùng repertoire, để số của người dùng và của bảng mức chuẩn tính cùng một cách | Không | +1 | Có |
| `wp_end_of_opening` | Khai cuộc | Xác suất thắng (góc nhìn người dùng) sau nước cuối của giai đoạn khai cuộc | Không | +1 | Có |
| `conversion_rate` | Tàn cuộc / mọi giai đoạn | % ván từng có `wp` của người dùng ≥ 80 mà thắng | Không | +1 | Có |
| `timeout_loss_rate` | Thời gian | % ván thua do hết giờ | Không | −1 | Có |
| `low_time_blunder_rate` | Thời gian | Số blunder khi còn < 10% thời gian ban đầu / số nước đi khi còn < 10% thời gian | Không | −1 | Có (ván có `%clk`) |
| `repertoire_recall` | Khai cuộc | % thẻ ôn `kind = opening` trả lời đúng trong cửa sổ 30 ngày | Không | +1 | Không (curriculum) |
| `puzzle_rating:<group>` | Chiến thuật / tàn cuộc | Glicko-2 theo nhóm chủ đề (`theme_ratings`), ví dụ `puzzle_rating:fork`, `puzzle_rating:endgame_rook` | Không | +1 | Không (curriculum) |
| `rating` | Kết quả | Elo trên nền tảng và thể thức của mục tiêu | Không | +1 | Không (chỉ để hiển thị) |

Thêm, bỏ hoặc đổi định nghĩa một chỉ số có mức chuẩn thì tăng `metrics_version` và dựng lại `benchmarks.sqlite`.

Chi tiết cách tính (`goals/metrics.py`: `game_stats` cho từng ván từ góc nhìn một người chơi, `window_metrics` cho cửa sổ ván):

- Tỷ lệ là phân số 0–1 (`conversion_rate = 0.52`); `avg_wp_drop`, `wp_end_of_opening` theo điểm %.
- `blunders_per_game` theo giai đoạn chia cho số ván người chơi có nước ở giai đoạn đó (không phải mọi ván đều vào tàn cuộc).
- `missed_tactic_rate`: cơ hội = thế cờ của người chơi có `wp_best − wp_second` ≥ ngưỡng `missed_tactic` và nước tốt nhất không phải ăn lại quân, kể cả khi người chơi đi đúng.
- `theory_depth` = `left_theory_ply − 1`; ván không rời cây khai cuộc thì lấy số ply của ván. `wp_end_of_opening` bỏ qua ván kết thúc ngay trong khai cuộc. `timeout_loss_rate` chia cho mọi ván trong cửa sổ.
- Chỉ số có mẫu số 0 (ví dụ không có cơ hội đòn nào) thì không có giá trị, không coi là 0.
- Khoảng tin cậy 80% của người dùng: bootstrap theo ván (`metrics.bootstrap_draws` lần), phân vị 10 và 90.
- Phân vị của bảng mức chuẩn tính trên **cửa sổ `metrics.window_games` ván** lấy ngẫu nhiên có hoàn lại từ ván của dải (cùng `bootstrap`), không phải trên từng ván lẻ, để cùng thang với chỉ số của người dùng (vốn là trung bình 30 ván). Hạn chế: ván của nhiều người trong dải bị trộn nên p25–p75 hẹp hơn độ chênh thật giữa các người chơi.
- `SkillService` chụp `skill_snapshots` (nền tảng của ván và `all`, thể thức của ván) sau mỗi sự kiện `game_analyzed`, trong thread riêng với kết nối DB riêng.
- `user_skills` (phát lại PGN và bootstrap, khoảng 1 s) được cache trong bộ nhớ theo (file DB, nền tảng, thể thức, danh sách ván của cửa sổ); sự kiện `game_analyzed` xóa cache vì ván phân tích lại giữ nguyên id. Vì vậy trang Mục tiêu, Cải thiện và kế hoạch tuần không tính lại khi chưa có ván mới.

### Dựng bảng mức chuẩn (`tools/benchmark_builder`)

Chạy phía nhà phát triển, ghi vào file làm việc `.devdata/benchmark_work.sqlite` để dừng (Ctrl+C) rồi chạy tiếp được:

1. `python -m tools.benchmark_builder sample --source <URL hoặc file .pgn.zst>`: đọc kho ván tháng của Lichess theo luồng (giải nén `zstd` bằng thư viện chuẩn của Python 3.15, không tải cả file), dừng khi đủ `benchmark.games_per_band` ván cho mỗi dải `[band_min, band_max)` rộng `band_width` và mỗi thể thức (mặc định blitz, rapid, classical; `--time-classes blitz` để chỉ bổ sung blitz). Thể thức có trong `benchmark.time_class_band_min` chỉ lấy mẫu từ dải đó trở lên (mặc định blitz từ 1500: 7 dải × `games_per_band`). `--elo 1800-2100 --per-band 400` lấy thêm mẫu riêng cho một khoảng Elo. Ván được lấy: rated, cờ tiêu chuẩn, `Termination` là `Normal` hoặc `Time forfeit`, không có bot, **cả hai** người chơi cùng dải, có `%clk`, đủ `min_moves_for_metrics` nước. Thể thức suy ra bằng cùng hàm `time_class_from_control` của app.
2. `python -m tools.benchmark_builder analyse --workers N --threads T`: mỗi ván một lượt đo (`evaluate_positions`, giống hệt lượt đo ván của người dùng: độ sâu, MultiPV, giới hạn thời gian mỗi thế cờ), rồi `build_rows` + `game_stats` cho **cả hai màu quân** (mỗi ván cho hai mẫu). `left_theory_ply` tính bằng cùng cây `chess-openings`. Không chạy phần phân tích thêm cho nước sai (độ sâu hiển thị, thế bỏ lượt). Thứ tự xen kẽ các dải để dừng giữa chừng vẫn có số liệu cân đối; `--high-first` thay vào đó làm hết dải Elo cao trước rồi mới xuống dải thấp (trong một dải vẫn xen kẽ thể thức); `--elo-first 1800-2100` làm hết khoảng đó rồi tới các dải gần nhất. `--time-classes rapid` chỉ lấy thể loại đó; `--per-band N` dừng mỗi dải khi đủ N ván đã xong (chạy bản nhỏ trước, sau đó chạy lại với N lớn hơn để bổ sung, ván cũ giữ nguyên). Đo thực tế (16 nhân, độ sâu đo theo config): khoảng 220 s/ván cho một worker 2 luồng.
3. `python -m tools.benchmark_builder build`: ghi `assets/benchmarks.sqlite` (bảng `benchmarks` như DDL ở trên, thêm bảng `meta`). Phân vị 25/50/75 tính trên cửa sổ `metrics.window_games` ván lấy lại có hoàn lại từ các mẫu của dải; `n_games` = số ván (không phải số mẫu). Từ chối dựng nếu ván mẫu được phân tích bằng nhiều bản Stockfish khác nhau; cảnh báo số ván dừng trước độ sâu đo do giới hạn thời gian. Sau đó chép bảng vào thư mục dữ liệu của app bản cài và bản phát triển (`--no-publish` để bỏ).

**Bảng mới nhất cho app.** App đọc `<thư mục dữ liệu>/benchmarks.sqlite` nếu có, không thì `assets/benchmarks.sqlite` đóng gói (`gap.use_data_dir` gọi khi khởi động; `goals.service.benchmarks_path`). Trong lúc `analyse` chạy, cứ `benchmark.publish_every` ván xong công cụ dựng lại bảng trong một thread riêng (kết nối SQLite riêng, WAL; khoảng 10–15 s) rồi ghi vào thư mục dữ liệu qua file tạm và đổi tên; kết thúc hoặc Ctrl+C thì dựng thêm một lần. App đang mở file thì bỏ qua lần đó. Trang **Mức chuẩn** (`GET /benchmarks`) và so sánh của trang Mục tiêu, Hồ sơ dùng chung bảng này nên số liệu tự cập nhật theo tiến độ phân tích. Bảng trong thư mục dữ liệu ghi `meta.window_games` khác `metrics.window_games` thì bị bỏ qua, dùng bảng đóng gói.

`python -m tools.benchmark_builder status` in số ván xong/chờ/lỗi và thời gian trung bình mỗi ván theo dải.

Trong lúc `analyse` chạy, công cụ ghi ảnh chụp tiến trình `benchmark_progress.json` (ghi nguyên tử sau mỗi ván và khi kết thúc) vào thư mục dữ liệu của app bản cài và bản phát triển: `state` (`running`, `finished`, `stopped`, `failed`), `started_at`, `updated_at`, `workers`, `per_band`, `run {done, total, seconds_per_game, eta_s}` của lần chạy, `done`/`target` tổng và `bands[] {time_class, band, done, pending, failed, target}`. App đọc file này qua **`GET /benchmark/status`** → `{table: {installed, built_at?, groups?}, analysis: <ảnh chụp> | null}` và hiển thị trong Cài đặt (mục Bảng mức chuẩn, tự làm mới 30 giây một lần khi đang chạy). Ảnh chụp `running` không cập nhật quá `benchmark.progress_stale_min` phút thì trả `state: stalled` (tiến trình bị tắt ngang).

Tải qua URL: mất kết nối giữa chừng thì nối lại bằng header `Range` từ byte đã nhận (tối đa 20 lần, giãn cách tăng dần); bộ giải nén nhận dòng byte liền mạch nên không phải đọc lại từ đầu.

**Hồ sơ khai cuộc** (bảng `opening_profiles`, cùng file `benchmarks.sqlite`). Không cần engine cho từng ván nên dùng nhiều ván hơn mẫu mức chuẩn:

4. `python -m tools.benchmark_builder profiles --source <URL hoặc file>`: đọc kho ván, giữ ván rated, cờ tiêu chuẩn, `Normal`/`Time forfeit`, không bot, thể thức trong `--time-classes` (mặc định rapid, classical), Elo hai người đều trong `[band_min, band_max)` và chênh nhau không quá `profile_max_elo_diff`; dải của ván theo **Elo trung bình**. Họ khai cuộc = phần tên trước dấu hai chấm của tên `chess-openings` (cùng cách gắn tên như ván của người dùng). Lưu tối đa `profile_games_per_family_band` ván mỗi (họ, dải) vào `profile_games` (chỉ đặc trưng, không lưu PGN). Sau đó chấm thế cuối biến chính của các họ phổ biến ở độ sâu `profile_eval_depth` (`--no-eval` để bỏ; không có `--source` thì chỉ chấm).
5. `build` ghi thêm `opening_profiles` cho `profile_families` họ nhiều ván nhất: một dòng `band = 'all'` và một dòng mỗi dải có ít nhất `profile_min_games` ván.

Cách tính từng cột (mọi ngưỡng ở `[benchmark]` trong config):

| Cột | Cách tính |
| --- | --- |
| `eco_range` | Mã ECO nhỏ nhất – lớn nhất của các ván trong họ |
| `white_win`, `draw`, `black_win` | Tỷ lệ kết quả |
| `structures` | JSON top 3 vị trí tốt hai bên sau ply `profile_structure_ply` (nước 12), dạng `{"white": "a2 b2 c4 d4 e4 f2 g2 h3", "black": "...", "share", "white_score"}`; `share` tính trên các ván đi tới ply đó, `white_score` = điểm trung bình của Trắng |
| `castling` | JSON tỷ lệ `both_kingside`, `both_queenside`, `opposite`, `one_side`, `none` (kiểu nhập thành đầu tiên của mỗi bên) |
| `pawn_breaks` | JSON top `profile_top_breaks` nước phá tốt mỗi màu, `{"white": [{"move": "f4", "share"}], "black": [{"move": "...c5", "share"}]}`. Nước phá tốt = nước tốt không ăn quân, sau đó tấn công ít nhất một tốt đối phương, trong `profile_break_plies` ply đầu; `share` = tỷ lệ ván có nước đó |
| `avg_length` | Số nước trung bình (ply / 2) |
| `early_finish` | Tỷ lệ ván kết thúc trước nước `profile_early_finish_move` |
| `endgame_rate` | Tỷ lệ ván vào tàn cuộc (cùng ngưỡng `[phases]` như chỉ số) |
| `theory_branches_white`, `theory_branches_black` | Trong `profile_theory_plies` ply đầu: số nhánh do nước của màu đó tạo ra. Một nhánh = một nước được đi ở ít nhất `profile_branch_share` số ván của họ (và dải), tại thế cờ có từ hai nước như vậy trở lên |
| `mainline_eval_cp` | Điểm Stockfish (góc nhìn Trắng) ở thế cuối dòng `chess-openings` mang đúng tên họ (dòng ngắn nhất; không có thì dòng ngắn nhất của họ); `NULL` nếu chưa chấm |

### Khoảng cách và độ ưu tiên

- Mỗi chỉ số có chiều tốt `dir` = +1 (càng cao càng tốt) hoặc −1 (càng thấp càng tốt).
- `gap = clamp(dir × (median_band − value) / (p75_band − p25_band), 0, 3)`; gap = 0 nghĩa là đã đạt trung vị dải mục tiêu.
- `priority = gap × weight(metric, band)`; trọng số mặc định ưu tiên chiến thuật ở dải thấp và tăng dần tàn cuộc, khai cuộc ở dải cao. Cửa sổ dưới `goals.min_sample_games` ván thì không xếp hạng. Ngoài ra mỗi chỉ số cần đủ số mẫu của chính nó, tính riêng từng giai đoạn (`goals.min_samples`: ván, nước đi hoặc cơ hội tactic), để một lần bỏ lỡ trên một cơ hội không thành “100%”.
- Bảng ánh xạ chỉ số + giai đoạn → chủ đề puzzle (`curriculum`), ví dụ blunder trung cuộc có motif `fork` → \[`fork`, `middlegame`\]; tỷ lệ chuyển hóa thấp → \[`advantage`, `endgame`\]; motif được lấy từ các sai lầm thật của người dùng nên bộ puzzle bám sát điểm yếu. Chi tiết ở mục “Trọng tâm tuần”.

### Trọng tâm tuần (`backend/goals/plan.py`)

- **Curriculum** (`puzzle_themes`): chỉ số chiến thuật (`blunders_per_game`, `missed_tactic_rate`, `avg_wp_drop`) lấy motif hay gặp nhất trong sai lầm của người dùng ở giai đoạn đó; không có motif thì theo bảng: `blunders_per_game` → `hangingPiece`, `conversion_rate` → `advantage` + `endgame`, `theory_depth`/`wp_end_of_opening`/`repertoire_recall` → `opening`, `timeout_loss_rate`/`low_time_blunder_rate` → `short`; `puzzle_rating:<nhóm>` → chủ đề đầu của nhóm. Sau đó thêm nhãn giai đoạn (`opening`/`middlegame`/`endgame`) nếu trọng tâm gắn giai đoạn. Chủ đề là giao: puzzle phải có đủ.
- **Điểm yếu** (trang Cải thiện, bộ chọn): xếp theo `priority` của gap analysis (tối đa `plan.improve_weaknesses`), mỗi điểm kèm chủ đề puzzle và `plan.examples_per_weakness` ván minh họa (sai lầm nặng nhất đúng loại, ưu tiên đúng motif). Khi chưa xếp hạng được (chưa có bảng mức chuẩn, bảng không khớp, hoặc dưới `goals.min_sample_games` ván) thì dùng **dự phòng theo sai lầm thật** (`source: "mistakes"`): blunder và bỏ lỡ đòn theo giai đoạn trong cửa sổ ván, xếp theo số lần mỗi ván.
- **Quỹ tuần**: `minutes_per_week` của mục tiêu trừ thời gian ôn thẻ (`review.minutes_per_card` × số thẻ: thẻ đã ôn đến hạn trước hết tuần, cộng thẻ mới tối đa 7 × `review.new_per_day`), nhưng phần cho puzzle không dưới `plan.min_puzzle_share` của quỹ; phần đó chia `plan.minutes_per_puzzle` ra số bài tối đa.
- **Bộ chọn theo quy tắc**: `plan.focus_count` điểm yếu đầu; tổng số bài = số bài tối đa (phong cách “ít mà sâu” trong `coach_prefs.training_style` nhân `plan.deep_factor`), chia theo độ ưu tiên.
- **Lưu** (`save_plan`, `PUT /goals/{id}/plan`): tuần quy về thứ Hai (giờ máy); kiểm tra theo thứ tự, lỗi trả mã để Claude tự sửa: `empty_plan`, `too_many_focus` (> `plan.max_focus`), `invalid_metric` (kèm danh sách mã hợp lệ), `unknown_theme` (không phải nhãn Lichess), `duplicate_focus` (trùng chỉ số + giai đoạn), `plan_over_budget` (kèm `total_puzzles`, `total_minutes`, `puzzle_minutes`, `review_minutes`, `max_puzzles`). Lưu lại cùng tuần thì ghi đè.
- **Tuần mới**: khi đọc kế hoạch tuần hiện tại mà chưa có, kế hoạch tuần trước do Claude hoặc người dùng lập được mang sang nguyên (không kiểm tra quỹ); nếu tuần trước do bộ quy tắc lập hoặc không có thì lưu đề xuất mới của bộ quy tắc. Kế hoạch do bộ quy tắc lập mà tổng số bài bằng 0 cũng được đề xuất lại khi đọc.
- **Số bài đã làm** (`done_count`): lượt giải puzzle trong tuần (không tính lượt ôn thẻ, nguồn `review`) gán cho trọng tâm đầu tiên có tập chủ đề là tập con chủ đề của puzzle; trọng tâm `repertoire_recall` đếm lượt ôn thẻ khai cuộc.
- **Tiến độ** (`get_progress`, `GET /goals/{id}/progress?period=week|month|all`): chỉ số ở ảnh chụp mới nhất so với ảnh chụp tại đầu kỳ (`trend` = `improved`/`worse` theo chiều tốt; `achieved` khi tốt hơn hoặc bằng trung vị dải ở mọi ảnh chụp trong `plan.achieved_weeks` tuần qua và ảnh chụp ngay trước đó); Elo từng nền tảng (thể thức của mục tiêu) đầu kỳ và hiện tại; dự báo = hồi quy tuyến tính Elo theo ngày trong 90 ngày (cần `plan.forecast_min_points` mốc trải `plan.forecast_min_days` ngày) tới thời hạn, kèm `on_track` và số Elo cần mỗi tuần; số puzzle/thẻ đã làm trong kỳ; `repertoire_recall` (30 ngày); kế hoạch tuần.

### Elo puzzle theo chủ đề

- Glicko-2 riêng cho `overall` và cho từng nhóm chủ đề (khoảng 15 nhóm, gộp từ nhãn Lichess). Nhóm mới khởi đầu bằng rating `overall`, RD = 350.
- Mỗi lượt giải là một “ván” với đối thủ có rating và RD của puzzle; cập nhật `overall` và mọi nhóm mà puzzle thuộc về. Giải sai nước đầu hoặc xem đáp án tính là thua.
- Puzzle được chọn trong khoảng rating nhóm ±150 (mặc định, chỉnh được trong Cài đặt), lọc theo độ phổ biến tối thiểu 80 và số lượt giải tối thiểu 1.000, ưu tiên `popularity` cao, bỏ bài đã giải đúng trong 30 ngày.
- Mã nguồn: `backend/puzzles/` (`glicko2.py` theo bài của Glickman 2012, `themes.py` 18 nhóm gộp từ nhãn Lichess, `store.py` nạp/chọn/ghi lượt giải, `service.py` nạp nền). Cấu hình `[puzzles]`. Nhóm của bộ lọc = nhóm của chủ đề đầu tiên có nhóm, không có thì `overall`. Nhiều chủ đề = giao (ví dụ `fork` + `middlegame`). Lấy `count × candidate_factor` bài phổ biến nhất trong bộ lọc rồi chọn ngẫu nhiên `count` bài.
- Nạp kho (`POST /puzzles/import`, `backend/puzzles/service.py`, `bulk.py`) chạy trong luồng riêng với kết nối SQLite riêng, không đi qua hàng đợi `jobs` (làn chính chạy tuần tự) để không chặn phân tích ván. Mọi file làm việc nằm trong `puzzle_import/` cạnh DB (`source.json` ghi nguồn); xong thì xóa thư mục. Bốn bước (`importing.stage`):
  1. `download`: tải `puzzles.url` (khoảng 300 MB nén) về `puzzle_import/<tên file>`; phần dở dang ở `.part`, lần sau tải tiếp bằng `Range`. Nguồn là file trên máy thì bỏ bước này.
  2. `import`: giải nén theo luồng, ghi nối đuôi vào `puzzle_import/stage.db` (bảng `p`, `t`; không thuộc schema app) theo lô `batch_size`; số dòng đã xong (`rows_done`) ghi trong cùng transaction với lô, chạy tiếp thì bỏ qua chừng ấy dòng.
  3. `sort`: chép sang `ps`/`ts` theo đúng thứ tự khóa của `puzzles`/`puzzle_theme` (rowid = thứ tự khóa).
  4. `merge`: chèn vào `puzzles.sqlite` theo khúc `merge_chunk` dòng, mỗi khúc một transaction (DB chính là file khác nên không bị khóa); `INSERT OR REPLACE` cho `puzzles`, `INSERT OR IGNORE` cho `puzzle_theme`, nên làm lại một khúc không sai dữ liệu. Nạp lại khi kho đã đầy đủ thì xóa `puzzle_theme` trước bước gộp chủ đề (khóa chứa rating/popularity/nb_plays có thể đã đổi).

  Lý do: chèn thẳng theo thứ tự file vào `puzzle_theme` (khoảng 25 triệu dòng, khóa bắt đầu bằng chủ đề) là chèn ngẫu nhiên vào B-tree lớn hơn bộ nhớ đệm, càng về sau càng chậm. Mở app khi còn `puzzle_import/source.json` thì tự chạy tiếp (`resume_pending`); `/puzzles/status` trả `paused: true` khi có việc dở mà không chạy. Trạng thái kho lưu ở bảng `store_state` (`count`, `imported_at`, `source`) trong `puzzles.sqlite`, chỉ ghi khi gộp xong.

### Thẻ ôn FSRS

- Nguồn thẻ: sai lầm của người dùng có `kind` trong `review.mistake_kinds` (tạo khi khởi động cho các ván đã phân tích và sau mỗi sự kiện `game_analyzed`); nước Claude chọn trong `save_session_note.review_plies` (chỉ nước của người dùng, nước khác vào `cards_skipped`); nút “Thêm vào thẻ ôn” (`POST /training/cards`); puzzle giải sai hoặc xem đáp án; nút yếu hoặc được ghim trong repertoire (xem mục Repertoire).
- Thẻ `mistake` khóa theo (`game_id`, `ply`) nên giữ lịch ôn khi phân tích lại ván; đáp án là `move_analysis.best_uci` (một nước). Thẻ puzzle bắt đầu sau nước đầu của đối phương, đáp án là cả lời giải.
- Lịch ôn: thư viện `fsrs` (`review.desired_retention`, `review.enable_fuzzing`). Sai = Again; đúng = Good, người dùng có thể chọn Hard/Easy. Ôn thẻ puzzle còn ghi lượt giải nguồn `review` và cập nhật Elo puzzle.
- **Hạn mức thẻ mới**: thẻ chưa ôn lần nào (`reps = 0`) chỉ được đưa ra `review.new_per_day` thẻ mỗi ngày (giờ máy, trừ số thẻ đã ôn lần đầu trong ngày). Thứ tự: thẻ khai cuộc, puzzle và thẻ người dùng/Claude tự chọn (`source` khác `app`); rồi blunder, `missed_tactic`, mistake; trong mỗi nhóm `wp_drop` lớn trước. Thẻ đã ôn luôn được đưa ra khi đến hạn, xếp trước thẻ mới.
- API: `GET /training/due?limit=&kind=` (`due_count` = thẻ ôn được ngay, `new_waiting` = thẻ mới còn xếp hàng, `total`, `next_due`, `cards[]` kèm ngữ cảnh ván hoặc puzzle), `POST /training/{id}/answer` (`correct`, `rating?`, `seconds?`), `POST /training/cards`, `DELETE /training/{id}` (tạm ẩn).

### Repertoire suy ra từ ván

- Duyệt `repertoire.max_plies` ply đầu (mặc định 24, tức 12 nước) của các ván không thuộc `metrics.excluded_time_classes` (bullet không tính) theo từng màu; tại thế cờ người dùng phải đi, một nước thuộc repertoire nếu được chơi từ `repertoire.min_times` lần (3) và chiếm từ `repertoire.min_share` (60%) số lần gặp thế đó. Thế cờ gộp theo EPD nên chuyển thế (transposition) tính chung một nút.
- `score` = điểm trung bình của người dùng sau nước đó. `engine_ok`, `wp_drop`, `best_uci` lấy từ `move_analysis` của các lần đi nước này trong ván đã phân tích: `engine_ok = 0` nếu `wp_drop` trung vị vượt ngưỡng `classification.inaccuracy`, `best_uci` là nước engine chọn nhiều nhất; chưa có ván phân tích thì `engine_ok` là NULL (không coi là yếu).
- Thẻ ôn `kind = opening` chỉ tạo cho nút yếu (`engine_ok = 0`, đáp án là nước của engine) và nút người dùng ghim (đáp án là nước quen dùng nếu không yếu), để repertoire vài trăm nút không thành vài trăm thẻ. Nút hết cần thẻ (bỏ, hết yếu, bỏ ghim): thẻ chưa ôn lần nào bị xóa, thẻ đã ôn bị tạm ẩn để giữ lịch sử.
- Tính lại (`backend/openings/repertoire.py`, `RepertoireService`) chạy ở luồng riêng sau sự kiện `sync_finished` và khi khởi động; nút suy luận không còn đạt ngưỡng bị xóa cùng thẻ; dòng có `user_status` hoặc `origin = 'user'` không bị ghi đè hay xóa. Người dùng ghim (`pinned`) hoặc bỏ (`removed`, ẩn khỏi danh sách).
- API: `GET /repertoire?weak=` (danh sách nút: `id`, `color`, `fen`, `ply`, `move_uci`, `move_san`, `times`, `share`, `score`, `engine_ok`, `wp_drop`, `best_uci`, `best_san`, `user_status`; `weak=true` chỉ nút yếu), `POST /repertoire/rebuild` (tính lại ngay, trả số nút thêm/cập nhật/xóa), `PUT /repertoire/{id}` với `{"status": "pinned" | "removed" | null}` (lỗi `repertoire_not_found`).
- `lookup_knowledge` phần `opening` trả `in_repertoire` và, nếu có, `repertoire` (`move_san`, `times`, `share`, `score`, `engine_ok`, `best_san`) của thế cờ đó.

### Study (`backend/study/`)

- **Nội dung:** `assets/study/<openings|middlegame|pawn_endgame|rook_endgame>/<id>.json`, định dạng ở `models.py`; lời văn có đủ `vi`, `en`. Dạng bài: `choice`, `move`, `wdl`, `playout`, `line`.
- **Tổng quan (`overview`, bắt buộc):** đọc trước bài giảng, gồm `about` (bức tranh chung), `white`/`black` (mục tiêu mỗi bên), `principles` (2–4 nguyên tắc). Khai cuộc bắt buộc có thêm `moves` (thế cờ minh họa, `verify` kiểm như biến khai cuộc), `strengths`, `weaknesses` nhìn từ bên người học; tàn cuộc dùng thế cờ của phần giảng đầu tiên. Lời tiếng Việt viết tự nhiên, không dịch từng chữ từ tiếng Anh.
- **Phần bài giảng (`sections`):** ngoài biến chính, mỗi phần có thể có `notes` (giải thích từng nước), `branches` (“nếu đi khác thì sao”: nước, kết quả, cách tiếp diễn; `verify` kiểm kết quả từng nước bằng tablebase) và `asides` (`story` hoặc `tip`, bắt buộc có `sources` với URL https). Máy không kiểm được chuyện lịch sử: `verify` liệt kê từng `story`, trang duyệt hiện đoạn trích `quote` để người duyệt đối chiếu. Điều nguồn chỉ nêu là phỏng đoán thì bài cũng phải viết là phỏng đoán.
- **Kiểm và duyệt:** `python -m tools.study_builder verify|preview|approve`. `verify` so mọi đáp án với tablebase (≤ 7 quân) hoặc Stockfish (`study.verify_depth`) và cây khai cuộc, ghi hash nội dung vào `verified.json`. Có file Syzygy WDL 3–5 quân trong `.devdata/syzygy` thì tra tại chỗ, còn lại hỏi Lichess có giãn cách (`syzygy.py`). `verify` không đọc được lời văn: người soạn phải tự đối chiếu câu chữ với tablebase/engine và nguồn. `approve <id>` ghi hash vào `reviews.json`, chỉ chạy sau khi người dùng đã đọc bài. Bản phát hành chỉ nạp bài khớp cả hai hash; `--dev` nạp cả bài nháp.
- **Tablebase:** chỉ gửi FEN. `cursed-win`/`blessed-loss` là hòa; `maybe-*`, `unknown` coi như không có kết quả. HTTP 429 thì ngừng gọi `tablebase.backoff_s` giây.
- **Playout:** nước làm kết quả kém mục tiêu là sai. Máy đi theo `plan` của bài nếu vẫn giữ kết quả, không thì nước tablebase xếp đầu mà không lặp thế cờ. Không gọi được tablebase thì dùng `engine_live` (`method = "engine"`, giao diện ghi rõ).
- **Trắc nghiệm tổng hợp** (`quiz.py`): câu hỏi sinh từ nội dung bài học đã kiểm, không soạn thêm và không dùng LLM. Dạng: `name`, `next_move`, `sequence`, `why`, `idea`, `result`, `lesson`, `best_move` (nước sai là nước đã kiểm là kém hơn), `moves_of` (chuỗi nước tới biến có tên), `plan` (mục tiêu của một bên), `character` (open/semi-open/closed/semi-closed theo hai nước đầu). Nước sai lấy từ nước hợp lệ không dẫn tới thế nào trong cây khai cuộc hay trong các bài. Id câu hỏi chứa seed nên backend dựng lại được câu để chấm, không lưu trạng thái.
- **Tìm tọa độ:** chạy ở giao diện, backend chỉ lưu kết quả và kỷ lục theo kiểu chơi (`<giây>-<bên>`).
- **Điểm:** bài tập 1 (đúng ngay) / 0.5 (thử lại hoặc xem gợi ý) / 0, lấy lần gần nhất; bài học 0–100 theo `study.weights`. “Đã vững”: từ `mastery_score` và lần làm gần nhất của mọi bài cốt lõi là đúng ngay, sau khi học xong ít nhất `mastery_days` ngày. Không quy ra Elo, không ảnh hưởng `theme_ratings`.
- **Lịch ôn:** bài sai ở lượt đầu và bài cốt lõi khi học xong. FSRS không dùng bước “học lại sau vài phút”.
- **Tín hiệu (`signals.py`):** dùng cùng cửa sổ và số liệu với `profile_overview`: kết quả khai cuộc theo màu, nút repertoire yếu, chỉ số so với mức chuẩn, mức mất xác suất thắng theo loại tàn cuộc (chỉ tốt / xe và tốt), sai lầm ở đúng loại quân của bài (`signals.materials`), Elo puzzle tàn cuộc. Số theo loại tàn cuộc chỉ dùng ở đây, không thuộc danh mục chỉ số.
- **Gợi ý (`recommend.py`):** `(1 − Π(1 − mức yếu × độ tin cậy)) × (1 − điểm/100) × độ hợp trình`; bỏ tín hiệu yếu hơn `min_need`; bài `requires` chưa xong được gợi ý trước; thiếu thì bổ sung theo lộ trình cơ bản. Không dùng LLM.

### Ghi chú nước đi (`backend/profile/move_notes.py`)

Người dùng ghi chú một nước **của mình** trên trang ván: `intent` (mục đích: `attack`, `defense`, `tactic`, `plan`, `development`, `prophylaxis`, `trade`, `time_pressure`, `other`), `confidence` (`sure`, `unsure`, `guess`) và `text` (suy nghĩ lúc đi). Cần ít nhất một trong ba; ghi lại cùng nước thì ghi đè. Ghi chú không thay đổi phân tích hay chỉ số.

**Tổng hợp** (`GET /move-notes/summary`, cũng nằm trong `GET /profile` và `get_player_profile`): trên ghi chú thuộc cửa sổ ván của trang Hồ sơ (cùng bộ lọc), ghép với `move_analysis` của nước đó:

- Theo `intent` và theo `confidence`: số ghi chú `n`, `accuracy` = trung bình cộng độ chính xác từng nước (công thức từng nước của trang Hồ sơ, không gộp theo ván), `error_rate` = tỷ lệ nước `mistake` hoặc `blunder`.
- `style`: tỷ trọng từng `intent` trên mọi ghi chú có `intent`; `dominant` = intent có tỷ trọng ≥ `notes.style_share` (nếu có).
- `insights` (quy tắc cố định, chỉ xét nhóm có `n` ≥ `notes.min_notes`; ít hơn thì không nêu):
  - `risky_intent`: một `intent` có `error_rate` ≥ `notes.risky_error_rate`; kèm chủ đề puzzle gợi ý theo intent (`attack` → `attackingF2F7`, `kingsideAttack`, `sacrifice`; `defense` → `defensiveMove`; `tactic` → `fork`, `pin`, `discoveredAttack`; `development` → `opening`; `prophylaxis` → `defensiveMove`, `quietMove`; `trade` → `endgame`; `time_pressure` → `short`; `plan`, `other` → không có, nên xem lại ván).
  - `overconfident`: nhóm `sure` có `error_rate` ≥ `notes.overconfident_rate`; gợi ý thói quen kiểm tra an toàn (nhãn `no_blunder_check`, chủ đề `hangingPiece`).
  - `underconfident`: nhóm `unsure` + `guess` có tỷ lệ nước `best`/`good` ≥ `notes.underconfident_good_rate`.
  - `mindset_link`: cặp (`intent`, nhãn tư duy hiệu lực) xuất hiện ở ít nhất `notes.min_notes` sai lầm có ghi chú.
- `recent`: tối đa 10 ghi chú mới nhất có `text` (để hiển thị và để Claude đọc nguyên văn).

Nhận định là thống kê, không phải kết luận về tính cách (quy tắc T6, T8 trong `docs/coach-rules.md`). Nội dung `text` không ghi vào log.

### Trang Hồ sơ (`backend/profile/overview.py`)

Tổng hợp chỉ để hiển thị, không vào bảng mức chuẩn (không đổi `metrics_version`). Cửa sổ = `games` ván đã phân tích gần nhất cùng bộ lọc (nền tảng, thể thức), cùng điều kiện với cửa sổ chỉ số (`counts_for_metrics = 1`, `analysis_status = 'done'`); mặc định `profile.default_games`. App không tự phân tích bù ván cũ cho trang này.

- **Độ chính xác từng nước** (công thức công khai của Lichess, theo mức giảm xác suất thắng đã lưu): `acc = clamp(103.1668 · e^(−0.04354 · wp_drop) − 3.1669, 0, 100)`, `wp_drop` theo điểm %. Gộp theo ván như Lichess (`backend/profile/overview.py`): mỗi nước được cộng 1 điểm (bù sai số phân tích) rồi kẹp 0–100; trọng số độ biến động của nước = độ lệch chuẩn (kẹp [0,5; 12]) của cửa sổ trượt cỡ `clamp(số nước của ván / 10, 2, 8)` trên chuỗi xác suất thắng (góc nhìn Trắng) của mọi thế cờ trong ván, kể cả nước của đối thủ. `accuracy` của một ván trong một giai đoạn = (trung bình có trọng số + trung bình điều hòa) / 2 trên nước của người dùng thuộc giai đoạn đó; `accuracy` của giai đoạn = trung bình các ván có nước trong giai đoạn. Trung bình điều hòa làm nước hỏng kéo điểm xuống mạnh; trung bình cộng mọi nước (cách cũ, trước 2026-12-25) cho số cao hơn khoảng 10 điểm. Khác Lichess: dùng `wp_drop` đã lưu (so với nước tốt nhất) thay cho chênh lệch giữa hai thế liền nhau.
- **Chất lượng nước**: số nước của người dùng theo `class` (`best`, `good`, `inaccuracy`, `mistake`, `blunder`) cho `all` và từng giai đoạn; `blunder_rate` = blunder / số nước (0–1). `missed_tactic` không phải một `class` nên nằm trong chỉ số `missed_tactic_rate`.
- **Chỉ số kỹ năng**: `user_skills` với cỡ cửa sổ của trang (khoảng tin cậy 80% như trang Mục tiêu). So mức chuẩn khi nền tảng khác `all`, thể thức có bảng mức chuẩn (`blitz`, `rapid`, `classical`) và `Benchmarks.status = ok`: dải = `band_for(to_lichess(Elo hiện tại), thể thức)` (dưới `time_class_band_min` của thể thức thì lấy dải thấp nhất có sẵn).
- **Xu hướng**: `skill_snapshots` (phase `all`) của nền tảng và thể thức trong `profile.trend_days` ngày gần nhất.
- **Elo**: mỗi nền tảng (theo bộ lọc) Elo hiện tại, cao nhất và chuỗi `rating_history` trong `profile.elo_history_days` ngày.
- **Kết quả**: thắng/hòa/thua theo màu quân trong cửa sổ; khai cuộc gộp theo họ (`family_of`, cùng cách gắn tên như `get_player_profile`), chỉ họ có ít nhất `profile.opening_min_games` ván, điểm = (thắng + 0,5 × hòa) / số ván; `best` = tối đa 5 họ điểm cao nhất có điểm ≥ 0,5, `worst` = tối đa 5 họ điểm thấp nhất có điểm < 0,5.
- Kèm tóm tắt hồ sơ tư duy (`mindset.profile`) và Elo puzzle theo nhóm (`/puzzles/ratings`).
- Tính trong thread riêng với kết nối DB riêng (WAL) để không chặn vòng lặp sự kiện.

### Hồ sơ tư duy, phản hồi nhãn và chế độ luyện tư duy (`backend/profile/mindset.py`)

- **Phản hồi nhãn** (`POST /mistakes/{id}/mindset-feedback`, cùng cột với `save_session_note.mindset_updates`): `{"verdict": "confirm" | "reject" | "relabel" | null, "label"?, "note"?}`; `relabel` cần nhãn trong danh sách (lỗi `invalid_label`), `null` xóa phản hồi. `GET /games/{id}` trả thêm `mindset_feedback`, `mindset_user_label`, `mindset_user_note` cho mỗi sai lầm; trang ván có nút “Đúng” / “Không đúng, thực ra tôi đã nghĩ…”.
- **Nhãn hiệu lực**: `relabel` → nhãn người dùng chọn; `reject` → không tính; còn lại → nhãn của quy tắc.
- **Hồ sơ** (`GET /mindset/profile`, cũng có trong `/improve`): trên mistake/blunder của `mindset.profile_games` ván đã phân tích gần nhất; bằng chứng mỗi nhãn = số sai lầm mang nhãn hiệu lực + `mindset.drill_weight` × số bước sai tương ứng trong chế độ luyện tư duy (ứng viên → `no_cct`, an toàn → `no_blunder_check`; bước đe dọa chỉ thống kê riêng); `share` = bằng chứng / tổng; `enough` khi bằng chứng ≥ `mindset.profile_min_count` (chỉ khi đó mới nêu thành thói quen). Kèm chủ đề puzzle gợi ý theo nhãn (`no_blunder_check` → `hangingPiece`, `no_cct` → mọi chủ đề, `rushed`/`miscalculation` → `long`, `greedy` → `sacrifice`, `let_go` → `advantage`, `time_panic` → `short`, `no_plan` → không có, nên xem lại ván), thống kê lượt luyện, và `rule_feedback` (tỷ lệ nhãn bị sửa hoặc bác bỏ theo từng quy tắc, để chỉnh quy tắc).
- **Chế độ luyện tư duy** (`POST /training/{id}/drill`, chỉ cho thẻ `mistake`; trang Ôn tập bật mặc định khi `training_style = deep`): người dùng (1) vẽ mũi tên đe dọa của đối thủ hoặc chọn “không có”, (2) chọn 1–3 nước ứng viên, (3) chọn nước, (4) vẽ nước đáp mạnh nhất của đối thủ sau nước đó hoặc chọn “an toàn”. Chấm bằng phân tích đã lưu, không gọi engine: đe dọa = nước đầu của thế bỏ lượt khi `wp_loss` ≥ `mindset.threat_wp` (so ô đích; phân tích bản cũ không có khóa `threat` thì không chấm); nước tốt = `best_uci` và các biến trong `top_lines` mất dưới ngưỡng inaccuracy; an toàn: nước tốt → phải chọn “an toàn”, nước đã đi trong ván → phải chỉ ra nước đầu của biến phạt, nước khác → không chấm. Ghi `mindset_drills` và một lượt ôn FSRS (đúng = bước 3 đúng).
- **theme trong Cài đặt**: `GET /settings` trả `theme` (`dark` | `light` | `system`, mặc định `dark`); `PUT /settings` với `{"theme": ...}` ghi `settings.theme`. Chỉ ảnh hưởng giao diện, frontend áp bằng `data-theme` trên `<html>`.
- **ui_prefs trong Cài đặt**: `GET /settings` trả `ui_prefs` = `{sidebar_collapsed, board_scale}` (mặc định `false`, `1`; `board_scale` 0,5–1 là tỉ lệ so với cỡ bàn lớn nhất vừa màn hình); `PUT /settings` với `{"ui_prefs": {...}}` ghi đè từng khóa. Lưu ở backend vì cổng của bản desktop đổi mỗi lần mở nên localStorage không giữ được.
- **coach_prefs trong Cài đặt**: `GET /settings` trả `coach_prefs` (không gồm ngôn ngữ); `PUT /settings` với `{"coach_prefs": {explain_depth?, show_mindset?, training_style?, tone?}}` ghi đè từng khóa vào `settings.coach_prefs`.

### Đa ngôn ngữ

- Giao diện dùng `react-i18next` với hai file `vi.json`, `en.json`; nhận xét theo mẫu của M6 cũng lấy từ file mẫu theo ngôn ngữ.
- Thuật ngữ cờ (blunder, fork, pin, middlegame, tên khai cuộc, ký hiệu SAN) giữ nguyên tiếng Anh trong cả hai ngôn ngữ.
- Trang “Mục tiêu” (`#/goals`, `frontend/src/goals/GoalsPage.tsx`): chưa có mục tiêu active thì hiện form tạo (`POST /api/goals`); có thì hiện rating hiện tại, nhóm Lichess quy đổi (ghi chú quy đổi là ước lượng), khoảng ngày của cửa sổ ván, cảnh báo `insufficient_data` theo từng lý do, top điểm yếu kèm motif gợi ý luyện, và bảng từng chỉ số: giá trị của bạn (khoảng 80%), trung vị nhóm (p25–p75), gap. Định dạng theo đơn vị ở `frontend/src/lib/metrics.ts` (tỉ lệ → %, win % → %, blunder/ván → 2 chữ số).
- Trang “Mẹo & thuật ngữ” (`#/tips`): danh sách nhóm và mục ở `frontend/src/tips/sections.ts`, nội dung ở `tips.*` trong file i18n; mọi con số là tham số `{{...}}` lấy từ `GET /api/tips/params` (test kiểm tra mọi tham số đều có), nên đổi config thì trang tự đúng theo.
- Ngôn ngữ được chọn ở bước đầu của wizard và truyền cho Claude qua Project instructions và trường `lang` trong kết quả `get_current_view`, để Claude trả lời cùng ngôn ngữ.

## Đồng bộ ván đấu và chống trùng

Đồng bộ theo cơ chế kéo (pull): M8 chủ động hỏi Chess.com và Lichess; không có webhook, không cần đăng ký ứng dụng hay đăng nhập, chỉ cần username (Lichess thêm token tùy chọn để tải nhanh hơn). Mỗi ván chỉ được lưu và phân tích đúng một lần nhờ 5 lớp chống trùng.

### Thời điểm đồng bộ

| Kích hoạt | Cách làm |
| --- | --- |
| Mở app | Xếp một job `sync` cho từng nền tảng đã cấu hình |
| App đang mở | Mỗi 6 giờ (cấu hình trong `config.toml`) |
| Người dùng | Nút “Đồng bộ ngay” (`POST /sync`); UI hiển thị “lần đồng bộ cuối” vì API có thể trễ so với ván vừa chơi |
| Lần đầu cài | Wizard kéo toàn bộ lịch sử hoặc N tháng gần nhất |

### Luồng đồng bộ theo nền tảng

**Chess.com:**

1. `GET /pub/player/{user}/games/archives` → danh sách URL theo tháng.
2. Chỉ gọi các tháng từ tháng của `last_end_time` đến tháng hiện tại, kèm `If-None-Match: <etag đã lưu>`; 304 thì bỏ qua tháng đó.
3. Với mỗi ván: bỏ ván không phải cờ tiêu chuẩn; lấy ID số trong `url` của ván (ví dụ `.../game/live/123456789` → `123456789`) làm `platform_game_id`, vì đây cũng là ID trong tag `[Link]` của PGN tải từ Chess.com nên ván nhập tay được nhận ra là trùng (không dùng `uuid`, PGN không có trường này); ghi theo quy tắc upsert bên dưới.
4. `GET /pub/player/{user}/stats` → Elo hiện tại vào `rating_history` (lịch sử Elo dựng thêm từ cột Elo trong từng ván).
5. Gọi tuần tự, gửi `User-Agent` có tên app và cách liên hệ; gặp 429 thì chờ theo `Retry-After`.

**Lichess:**

1. `GET /api/games/user/{user}?since=<last_end_time+1>&clocks=true&evals=true&opening=true` (ndjson, đọc từng dòng).
2. Lấy `id` làm `platform_game_id`; ghi theo quy tắc upsert.
3. `GET /api/user/{user}/rating-history` → `rating_history`.

Ghi theo từng phần (Chess.com: mỗi tháng; Lichess: mỗi 200 ván): lưu ván, ETag của tháng và đẩy `sync_state.last_end_time` lên thời điểm kết thúc của ván mới nhất đã lưu (chỉ tiến, không lùi). Nhờ vậy ván hiện dần trên UI trong lần đồng bộ đầu (có thể hàng chục nghìn ván) và lỗi giữa chừng không mất phần đã tải. Khi xong: `last_success_at` = bây giờ, `last_error = NULL`, phát `sync_finished`. Tiến độ lần đồng bộ đang chạy trả trong `GET /sync/status` (`progress`: `done`/`total` tháng với Chess.com, số ván đã đọc với Lichess, `added`).

### Năm lớp chống trùng

| Lớp | Cách làm | Tác dụng |
| --- | --- | --- |
| 1. Mốc đồng bộ | `sync_state.last_end_time` cho từng nền tảng; Chess.com chỉ tải tháng từ mốc, Lichess dùng `since` | Giảm phần lớn dữ liệu tải lại |
| 2. ETag theo tháng (Chess.com) | Lưu `etag` từng tháng trong `sync_archive`; tháng không đổi trả 304 | Tháng cũ gần như không tốn bang thông |
| 3. Khóa duy nhất | `UNIQUE (platform, platform_game_id)` trên `games` | Lớp bảo đảm cuối: tải trùng cũng không lưu trùng |
| 4. Một job sync mỗi nền tảng | Khi xem xếp job: đã có job `sync` cùng nền tảng ở trạng thái `queued`/`running` thì bỏ qua | Hai lần đồng bộ không chạy song song |
| 5. Không phân tích lại | Chỉ xếp job `analyze` theo chính sách phân tích bên dưới hoặc khi `engine_version` đổi; job có khóa duy nhất `dedupe_key = 'analyze:<game_id>:<engine_version>'` | Không tốn CPU cho ván đã phân tích |

**Quy tắc upsert:**

```sql
-- Trong một transaction cho mỗi ván:
SELECT id FROM games WHERE platform = :platform AND platform_game_id = :pid;   -- có => ván cũ

INSERT INTO games (platform, platform_game_id, source, pgn, played_at, time_class, color, result, termination,
                   eco, user_elo, opp_elo, platform_eval, counts_for_metrics)
VALUES (:platform, :pid, :source, :pgn, :played_at, :time_class, :color, :result, :termination,
        :eco, :user_elo, :opp_elo, :platform_eval, :counts_for_metrics)
ON CONFLICT (platform, platform_game_id) DO UPDATE SET
  result   = excluded.result,     -- hiếm: kết quả bị điều chỉnh sau
  user_elo = excluded.user_elo,
  opp_elo  = excluded.opp_elo;
```

Nếu câu `SELECT` không trả về dòng nào thì đây là ván mới: app phát sự kiện `game_synced`. Ván cũ chỉ được cập nhật kết quả và Elo; nước đi và PGN không bao giờ bị ghi đè.

**Chính sách phân tích:** lịch sử đồng bộ có thể tới hàng chục nghìn ván (đa số bullet) nên không phân tích hết.

| Ván | Khi nào phân tích | Ưu tiên job |
| --- | --- | --- |
| Đồng bộ | Sau `sync_finished` và khi mở app: `analysis.auto_recent_games` (mặc định 30; cửa sổ chỉ số `metrics.window_games` rộng hơn và đầy dần qua các lần đồng bộ) ván có `counts_for_metrics = 1`, chơi trong `analysis.auto_max_age_days` ngày gần đây (mặc định 90), thời gian ban đầu mỗi bên ≥ `analysis.auto_min_base_s` (mặc định 180 s, đọc từ `TimeControl`, không tính increment; ván không rõ thời gian bị bỏ qua) gần nhất còn `analysis_status = 'pending'`, xếp mới nhất trước. Ván `failed` không tự xếp lại | 3 |
| Nhập PGN | Ngay khi nhập (người dùng chủ động đưa vào) | 3 |
| Người dùng mở ván / bấm “Phân tích lại” / bấm “Ưu tiên” hoặc “Phân tích” trên danh sách ván | Ngay (sau ván đang chạy); ván đang chờ trong hàng thì được nâng ưu tiên | 1 (trước cả `sync` = 2) |

API trả `analysis_status = 'none'` cho ván `pending` không có job `analyze` đang chờ/chạy (suy ra lúc đọc, không lưu); `games_pending_analysis` trong `GET /sync/status` đếm job `analyze` đang chờ/chạy.

Ván đang chạy có `analysis_progress` trong `GET /games` và `GET /games/{id}`: `{"stage": "positions", "done": 30, "total": 64}` khi phân tích từng thế cờ ở độ sâu đo, rồi `{"stage": "mistakes", "done": 1, "total": 3}` khi phân tích thêm các nước sai (độ sâu hiển thị và thế bỏ lượt); `null` khi không chạy. Tiến độ chỉ giữ trong bộ nhớ tiến trình app. UI làm mới mỗi 3 giây khi có ván đang chạy. `enqueue_recent` còn gỡ job tự động đang chờ (ưu tiên 3) của ván đồng bộ nằm ngoài N ván gần nhất, ví dụ sau khi giảm `auto_recent_games`.

**Giới hạn thời gian mỗi thế cờ:** phân tích nền dùng `Limit(depth, time = engine.max_time_per_position_s)` (mặc định 20 s, phải nhỏ hơn watchdog `request_timeout_s`). Máy chậm (chạy pin, CPU bị hạ xung) thì dừng ở độ sâu đã đạt thay vì quá thời hạn watchdog và làm hỏng cả ván; `move_analysis.depth` ghi độ sâu thấp nhất thực đạt trong lượt đo. Lượt phụ (biến hiển thị của nước sai ở `display_depth` và thế bỏ lượt tìm đe dọa) dùng giới hạn riêng, chặt hơn: `engine.display_time_per_position_s` (mặc định 3 s). Lượt này chỉ phục vụ hiển thị và nhãn mindset, không vào chỉ số hay bảng mức chuẩn (bộ dựng bảng chỉ chạy lượt đo), nên giảm thời gian ở đây không làm lệch so sánh với mức chuẩn; tàn cuộc ít quân và thế phức tạp có thể dừng sớm hơn `display_depth`.

**Ván nhập thủ công (PGN):** app tìm ID gốc trong tag `[Link]` hoặc `[Site]` (chess.com/game/…, lichess.org/…) để gán `platform` và `platform_game_id` đúng, nhờ đó lớp 3 hoạt động. Không có ID thì gán `platform = 'local'`, `platform_game_id = NULL` và tính dấu vân tay `fingerprint = sha1(ngày + hai người chơi + chuỗi nước UCI)`; trùng với ván đã có (chỉ mục duy nhất `idx_games_fp`) thì bỏ qua và báo “ván đã có” kèm liên kết tới ván cũ, không thêm bản thứ hai. Ván đồng bộ để `fingerprint = NULL`. Ván trên Chess.com và Lichess luôn là hai ván khác nhau nên không gộp chéo nền tảng.

### Bảng hỗ trợ

```sql
CREATE TABLE sync_state (
  platform        TEXT PRIMARY KEY,        -- chesscom / lichess
  username        TEXT NOT NULL,
  last_end_time   TEXT,                    -- thời điểm kết thúc ván mới nhất đã lưu
  last_success_at TEXT,
  last_error      TEXT
);

CREATE TABLE sync_archive (                -- chỉ Chess.com
  month      TEXT PRIMARY KEY,             -- YYYY-MM
  etag       TEXT,
  fetched_at TEXT NOT NULL
);
```

```sql
CREATE TABLE game_bookmarks (             -- 015: ván người dùng đánh dấu để xem lại / phân tích sâu sau
  game_id     INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
  note        TEXT NOT NULL DEFAULT '',    -- vì sao cần xem lại; tối đa notes.max_text_chars, không ghi log
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);
```

Đánh dấu nằm ở bảng riêng, không thêm cột vào `games`: đồng bộ lại chỉ cập nhật kết quả và Elo của ván, không chạm tới dấu.

`games.fingerprint` (chỉ mục duy nhất `idx_games_fp`) và `jobs.dedupe_key` (chỉ mục duy nhất `idx_jobs_dedupe`) đã có trong DDL cốt lõi ở trên; `001_init.sql` tạo đủ các bảng này ngay từ đầu, không cần `ALTER`.

Khi đổi username trên một nền tảng, app xóa `sync_state` và `sync_archive` của nền tảng đó rồi đồng bộ lại từ đầu; các ván cũ vẫn giữ nguyên.

## Hợp đồng API

Mọi endpoint REST nằm dưới tiền tố `/api` (ví dụ `/goals` trong bảng REST của tài liệu kiến trúc là `/api/goals`), dùng JSON UTF-8, nước đi trong request dùng UCI, nước đi trong response trả cả UCI và SAN, điểm tính bằng centipawn từ góc nhìn người dùng (riêng `WS /api/analysis/stream` dùng góc nhìn Trắng cho thanh đánh giá). Schema chi tiết sinh tự động từ Pydantic tại `/api/docs` (OpenAPI).

**Xác thực:** mọi lời gọi `/api` cần token của phiên (sinh lúc khởi động, ghi trong `runtime.json`): header `Authorization: Bearer <token>` (MCP server) hoặc cookie HttpOnly `cc_token` mà cửa sổ app nhận khi mở `/auth?token=...`. Backend chỉ nhận Host `127.0.0.1`/`localhost`. Token trong query string bị che khi ghi log.

**Định dạng lỗi chung:**

```json
{ "error": { "code": "plan_over_budget", "message": "Tổng 340 phút vượt quỹ 300 phút/tuần", "details": { "total": 340, "budget": 300 } } }
```

Mã lỗi dành cho Claude được viết để có thể tự sửa rồi gọi lại (ví dụ `plan_over_budget`, `game_not_found`, `app_not_running`, `invalid_fen`, `not_implemented`).

**Cập nhật và giới thiệu:** `GET /updates[?refresh=true]` trả `current`, `latest`, `available`, `page_url`, `notes`, `asset_name`, `error` (`network`, `no_release`, `no_installer`, `bad_version`, `disabled`, `http_<mã>`), `can_install` (chỉ bản đóng gói trên Windows; macOS chỉ báo bản mới qua `page_url`, asset `<updates.macos_asset_prefix><phiên bản>.dmg`) và `repo_url`; backend gọi GitHub Releases (`[updates]` trong config) một lần mỗi phiên, `refresh=true` gọi lại. `POST /updates/install` tải asset `ChessCoach-Setup-<phiên bản>.exe` của đúng repo đã cấu hình vào `<data_dir>/updates`, kiểm SHA-256 (`digest` của asset), chạy trình cài không hiện cửa sổ (`/VERYSILENT`, nhật ký `updates/install.log`) rồi đóng cửa sổ app, trình cài mở lại app khi xong; `GET /updates/status` (không gọi mạng) trả tiến độ tải `downloaded`, `total` (byte, `null` khi chưa biết) và `last_update` (`{version, ok}` hoặc `null`: kết quả lần cập nhật ngay trước phiên này, suy từ trình cài còn trong `<data_dir>/updates`); lỗi `update_unsupported` (409, chạy từ mã nguồn), `update_not_available` (409), `update_download_failed`, `update_checksum_mismatch` (502). Mục Giới thiệu trong Cài đặt hiện phiên bản, thông báo GPL và link tới mã nguồn của tag `v<phiên bản>`; `/THIRD_PARTY_NOTICES.txt` (không cần token) là file giấy phép thư viện sinh lúc đóng gói.

**Chat trong app (M12):** `GET/PUT /chat/settings` (`mode`: `desktop` | `in_app` | `none`, `provider`, `model`, `monthly_limit_usd`; trả thêm `has_key` theo hãng, danh sách model kèm giá, chi phí tháng), `PUT /chat/key` (lưu vào kho bí mật của hệ điều hành, không bao giờ trả lại key; chuỗi rỗng = xóa), `POST /chat/key/check` (chỉ đọc thông tin model, không tốn token), `GET /games/{id}/chat` (các cuộc chat của ván), `POST /games/{id}/chat` (`{text, session_id?, ply?}`), `POST /chat/stop`, `DELETE /chat/sessions/{id}`.

- `POST /games/{id}/chat` trả NDJSON: `started`, `thinking`, `tool` (`name`), `checking`, rồi `done` (`session_id`, `verified`, `unverified_items`, `usage`) hoặc `error`. Mỗi lúc một câu; câu trả lời chạy trong task riêng nên rời trang vẫn chạy tiếp.
- Vòng lặp: system prompt cố định (bộ quy tắc đầy đủ + `in_app_chat.{lang}.md`), tối đa `chat.max_tool_calls` lời gọi công cụ qua cùng tool registry. Lịch sử gửi lại chỉ gồm câu hỏi và câu trả lời, tối đa `chat.history_messages` tin.
- Kiểm tra trước khi hiện (`validator.py`): nước SAN phải có trong kết quả công cụ, trong ván hoặc trong câu hỏi, chuỗi nước phải đi được trên bàn; phần trăm phải khớp một trường tỷ lệ (`wp*`, `*_rate`, `share`…, phần bù 100 và hiệu hai số được chấp nhận), điểm engine phải khớp trường `cp`/`eval`; nhãn tư duy phải do công cụ trả. Sai thì yêu cầu viết lại một lần, vẫn sai thì hiện kèm nhãn “Chưa kiểm chứng” và ghi `tool_log` (`answer_check`).
- Chi phí ước tính theo bảng giá `[[chat.models]]`, ghi `llm_usage` sau mỗi lần gọi model; kiểm tra ngưỡng trước mỗi lần gọi nên lần cuối có thể vượt một ít.
- SDK của từng hãng chỉ nạp khi người dùng hỏi câu đầu tiên.

**Gói Claude Desktop:** `POST /coach/claude-extension` tạo `<thư mục dữ liệu>/claude/ChessCoach.mcpb` (chỉ có manifest trỏ tới `chesscoach-mcp` của bản đang cài, khoảng 2 KB) và mở bằng Claude Desktop.

**Công cụ (M3 và M12):** `GET /tools?lang=` trả schema 17 công cụ (`tools`), các mẫu câu lệnh (`prompts`: tên, tiêu đề, mô tả, tham số, văn bản có chỗ trống `{game_id}`; nguồn `backend/coach/prompts.{vi,en}.json`), bản rút gọn quy tắc (`instructions`) và `rules_version`; `GET /coach/rules?lang=` trả `rules_version`, `project_instructions`, `coach_rules` (bản đầy đủ theo ngôn ngữ, `coach_rules_language` cho biết ngôn ngữ thật trả về) và `mcp_server` (mục `mcpServers` cho `claude_desktop_config.json`: `command`, `args`, `env` khi dữ liệu không ở chỗ mặc định; Cài đặt hiện mục này để người dùng chép). Nguồn quy tắc: `backend/coach/rules/*.md`, phiên bản đọc từ dòng đầu `[rules_version: N]` (test kiểm tra `project_instructions.vi.md` khớp mục 11 của `docs/coach-rules.md` và mọi file cùng phiên bản); `POST /tools/{name}` chạy một công cụ qua tool registry (kiểm tra tham số, gọi service, cắt theo ngân sách token, ghi `tool_log`). M3 chỉ chuyển tiếp hai endpoint này; M12 gọi registry trực tiếp trong tiến trình. Mọi kết quả công cụ theo quy ước chung (xem `docs/coach-rules.md`, mục 12.3):

- `presentation` (tùy công cụ): gợi ý trình bày ngắn, ví dụ `explain_move` trả `{"template": "move_explanation_v1", "sections": [0,1,2,3,4,6,7,9,10,11], "variant": "mistake"}`.
- `insufficient_data`: khi thiếu dữ liệu, trả `{"insufficient_data": {"reason": "few_games", "have": 6, "need": 10}}` thay vì số liệu đoán.
- Nhãn tư duy luôn kèm `confidence` (`high`/`medium`) và `phrasing` dạng giả thuyết.
- `get_player_profile` trả `coach_prefs` và `rules_version`.
- `truncated: true` khi kết quả bị cắt theo ngân sách.

Tool registry (`backend/tools/registry.py`, danh mục ở `backend/tools/catalog.py`):

- Tham số khai báo bằng Pydantic (từ chối trường lạ), schema công bố đã bỏ `title` cho gọn. Tham số sai trả `invalid_params` kèm danh sách lỗi theo trường; công cụ chưa làm trong phiên bản này trả `not_implemented`; ngoại lệ không lường trước trả `internal_error` (chi tiết chỉ ghi log).
- `POST /api/tools/{name}` luôn trả HTTP 200, kể cả khi kết quả là `{"error": …}`, để MCP server chuyển nguyên cho Claude.
- Ngân sách token: `[tools]` trong config (`budgets.<tên công cụ>`, còn lại `default_budget`), ước tính = số ký tự JSON / `chars_per_token`. Vượt ngân sách thì bỏ dần phần tử cuối của danh sách dài nhất (danh sách luôn xếp phần quan trọng trước) và thêm `truncated: true`.
- Mỗi lời gọi ghi một dòng `tool_log` (tên, nơi gọi, token ước tính, thời gian, mã lỗi, có bị cắt không); không ghi tham số hay nội dung kết quả.
- Mô tả công cụ viết tiếng Anh, ngắn (≤ 140 ký tự), vì định nghĩa công cụ được gửi ở mọi lượt hỏi.

Trạng thái 17 công cụ trong v1 (công cụ chưa làm vẫn được khai báo, trả `not_implemented` để Claude nói rõ với người dùng):

| Công cụ | Trạng thái | Ghi chú |
| --- | --- | --- |
| `set_goal`, `get_gap_analysis` | Có | Dùng chung `backend/goals/service.py` với REST; `created_via = 'claude'` |
| `get_current_view`, `list_mistakes`, `get_game` | Có | `get_game` = digest + câu hỏi gợi ý; `full=true` trả PGN gọn (tag chính + nước) |
| `explain_move` | Có | Xem mục riêng bên dưới |
| `get_engine_lines` | Có | Thế cờ trong ván dùng biến đã lưu nếu đủ `n` biến, nếu không chạy Stockfish (giới hạn `tools.engine_time_s`, cache theo FEN); `move` thêm điểm, mức tụt và phân loại; góc nhìn người dùng (ván) hoặc bên đi (FEN) |
| `detect_motifs` | Có | Motif của chuỗi nước, sự kiện trực tiếp của nước đầu |
| `save_session_note` | Có | Kiểm tra ply trong ván, nhãn tư duy hợp lệ, nước có trong `mistakes`; cập nhật `mistakes.mindset_feedback/_user_label/_user_note`; `review_plies` lưu lại và tạo thẻ ôn (`cards_created`: các ply đã có thẻ); `source` là `claude` hoặc `chat` (chat trong app) |
| `lookup_knowledge` | Một phần | `opening` (cây `chess-openings`); `stats` (Lichess Explorer, cần token, cache `explorer_cache` `explorer.cache_days` ngày; lỗi trả trong `stats.error`); `books`, `tablebase` trả `not_implemented` |
| `get_player_profile` | Có | `coach_prefs` (mặc định `[coach]` trong config, ghi đè bằng `settings.coach_prefs`; `language` từ cài đặt), `rules_version`, Elo rút gọn (hiện tại, cao nhất, 6 tháng gần nhất), 5 họ khai cuộc điểm thấp nhất (≥ 3 ván), mục tiêu đang theo + top điểm yếu, motif sai hay gặp, `move_notes` (tóm tắt ghi chú: `count`, `style`, `insights`, `recent`) |
| `compare_with_past` | Có | Ván cùng họ khai cuộc và cùng màu quân (điểm, 3 ván gần nhất); motif sai của ván này đã gặp ở ván khác |
| `get_puzzles` | Có | `themes[]` (giao, có thể rỗng), `rating_min`/`rating_max` tùy chọn (mặc định Elo nhóm ± `puzzles.rating_window`), `count` ≤ 20; trả `start_fen`, `to_move`, `opponent_move`, `solution_san`, `rating`, `themes`; kho chưa nạp: `puzzles_not_imported` |
| `save_plan`, `get_progress` | Có | Dùng chung `backend/goals/plan.py` với REST; `save_plan` ghi `author = claude`, xem mục “Trọng tâm tuần” |
| `compare_openings` | Giai đoạn 6 | `not_implemented` (v1 cho phép, quy tắc G2) |
| `verify_line` | Có | Nhận `moves` (1–30 SAN hoặc UCI, có thể kèm số nước), `fen?`; trả `legal`, `illegal` (`ply`, `number`, `move`, `legal_sample`; phần trước đó vẫn được kiểm tra), `opening` (`names[]` mỗi khi đổi tên, `left_theory_ply`), `first_bad` (nước mistake/blunder đầu tiên kèm `better`, hoặc `null`), `final_eval` (góc nhìn Trắng), `moves[]` (`class`, `wp_drop`, `share` = tỷ lệ ván Lichess chọn nước đó cho `tools.verify_popularity_plies` nửa nước đầu, `null` = ngoài các nước hay gặp). Mỗi thế cờ tối đa `tools.verify_time_s` giây. Thiếu engine: `engine.error`; thiếu token hoặc mạng: `popularity.error` |

**`WS /api/analysis/stream`** (bảng phân tích top 3; điểm theo góc nhìn Trắng; thế cờ đã kết thúc trả `{"type": "game_over", "fen", "result", "reason"}` ngay, không chạy engine; lỗi trả `{"type": "error", "code", "message"}`):

```json
// client → server
{ "type": "analyze", "fen": "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3", "multipv": 3 }
// server → client, gửi lặp lại khi độ sâu tăng (tối đa 4 lần/giây)
{ "type": "lines", "depth": 22, "lines": [
  { "rank": 1, "cp": 38, "mate": null, "pv_uci": ["f1b5","a7a6","b5a4"], "pv_san": ["Bb5","a6","Ba4"] },
  { "rank": 2, "cp": 30, "mate": null, "pv_uci": ["f1c4","f8c5"], "pv_san": ["Bc4","Bc5"] },
  { "rank": 3, "cp": 25, "mate": null, "pv_uci": ["d2d4","e5d4"], "pv_san": ["d4","exd4"] } ] }
```

**`GET /games/{id}/explain?ply=<n>&depth=short|medium|deep`**: trả đúng định dạng của công cụ MCP `explain_move` theo ván (mục Công cụ MCP `explain_move` bên dưới, `explain_in_game`), không gọi engine lúc hỏi. Bảng Giải thích trong app hiển thị các mục theo `presentation.sections`; độ sâu mặc định lấy từ `coach_prefs.explain_depth`. Nước chưa phân tích: `analyzed: false`, không có số liệu xác suất thắng và tầng chiến thuật.

```json
{ "game_id": 7, "ply": 6, "is_user_move": true, "analyzed": true, "class": "blunder", "wp_drop": 49.9,
  "move": { "uci": "g8f6", "san": "Nf6" }, "best": { "uci": "g7g6", "san": "g6" },
  "layers": {
    "direct": [ { "type": "attacks", "piece": "n", "from": "g8", "to": "f6", "target": { "piece": "Q", "square": "h5" } } ],
    "tactical": [ { "type": "refutation_line", "pv_uci": ["h5f7"], "pv_san": ["Qxf7#"], "motifs": ["mate", "mateIn1"] },
                  { "type": "best_line", "pv_uci": ["g7g6", "h5f3"], "pv_san": ["g6", "Qf3"], "motifs": [] } ],
    "positional": [ { "type": "mobility_up", "side": "own", "before": 20, "after": 26 } ],
    "plan": { "error": "not_implemented" } },
  "presentation": { "order": ["direct", "tactical", "positional", "plan"], "depth": "medium", "ask_before_diagnosis": true } }
```

Mỗi sự kiện có `type` cố định (danh sách trong `backend/tactics/features.py`, `explain.py`) và tham số; UI và Claude diễn đạt theo mẫu, không thêm sự kiện ngoài danh sách (coach-rules mục 4). `side` là `own` (bên đi nước đang giải thích) hoặc `opponent`. `mistakes.motif` là motif chính: biến tốt nhất với `missed_tactic`, còn lại ưu tiên biến phạt.

**`POST /goals`** → **`GET /goals/{id}/gap`** (`GET /goals` liệt kê mục tiêu đang theo; `DELETE /goals/{id}` chuyển sang `abandoned`):

```json
// POST /goals  (thời hạn phải ở tương lai, nếu không trả 400 invalid_deadline)
{ "target_elo": 1900, "platform": "chesscom", "time_class": "rapid", "deadline": "2027-06-08", "minutes_per_week": 300 }
// 201
{ "goal_id": 3, "target_elo": 1900, "platform": "chesscom", "time_class": "rapid", "current_elo": 1720,
  "target_lichess_elo": 1980, "target_band": "1900-2000", "baseline_at": "2026-12-08T07:50:00Z", "status": "active", … }

// GET /goals/3/gap
{ "goal_id": 3, "band": "1900-2000", "target_elo": 1900, "target_lichess_elo": 1980, "sample_games": 30,
  "window": { "from": "2023-01-04T10:00:00Z", "to": "2026-02-18T09:12:00Z" },
  "metrics": [
    { "metric": "blunders_per_game", "phase": "all", "value": 1.9, "low": 1.5, "high": 2.3, "sample_games": 30, "dir": -1,
      "band_median": 1.3, "band_p25": 0.9, "band_p75": 1.7, "band_games": 300, "gap": 0.75, "priority": 0.82 },
    { "metric": "conversion_rate", "phase": "all", "value": 0.52, "dir": 1, "band_median": 0.68, "gap": 1.6, "priority": 1.7, … } ],
  "top_weaknesses": [
    { "metric": "conversion_rate", "phase": "all", "priority": 1.7, "focus_topics": [] },
    { "metric": "blunders_per_game", "phase": "middlegame", "priority": 0.9, "focus_topics": ["fork", "hangingPiece"] } ],
  "insufficient_data": [ { "reason": "few_games", "have": 6, "need": 10 } ] }
```

- Elo mục tiêu được quy đổi sang thang Lichess (`rating_map` trong config, bảng gần đúng, nội suy tuyến tính) rồi lấy dải chứa nó; ngoài phạm vi bảng thì lấy dải gần nhất.
- `gap` theo công thức ở mục “Khoảng cách và độ ưu tiên”, chặn ở `goals.max_gap`; p25 = p75 mà có thiếu hụt thì gap tối đa. `priority = gap × weight`, trọng số nội suy theo dải từ `goals.weights`. Dưới `goals.min_sample_games` ván thì `priority = null` và không có `top_weaknesses`. Chỉ số có ít mẫu hơn `goals.min_samples` thì có `insufficient_samples` (`have`, `need`) và không có `gap`, `priority`.
- `insufficient_data` (có thể nhiều lý do): `few_games`; `no_benchmark_for_time_class` (thể thức ngoài blitz/rapid/classical, hoặc bảng đã cài chưa có dòng nào cho thể thức này); `missing` (chưa có bảng ở thư mục dữ liệu lẫn `assets/benchmarks.sqlite`); `benchmark_mismatch` (kèm `built_with`, `current` = [engine_version, depth, metrics_version]).
- `focus_topics`: motif hay gặp nhất trong sai lầm của người dùng ở cửa sổ ván, chỉ cho chỉ số chiến thuật; chủ đề puzzle đầy đủ theo curriculum có ở `/goals/{id}/plan` và `/improve`.

**Trọng tâm tuần và trang Cải thiện** (quy tắc ở mục “Trọng tâm tuần”):

- `GET /goals/{id}/plan?week=` → `{ "plan": {plan_id, goal_id, week_start, author, note, updated_at, budget, focus[]} | null }`; không có `week` thì tạo kế hoạch tuần hiện tại nếu chưa có. Mỗi trọng tâm: `rank`, `metric`, `phase`, `puzzle_themes`, `suggested_count`, `done_count`, `rating_group`, `puzzle_rating`. `budget`: `minutes_per_week`, `review_cards_due`, `review_minutes`, `puzzle_minutes`, `minutes_per_puzzle`, `max_puzzles`.
- `GET /goals/{id}/plan/proposal`: đề xuất của bộ chọn quy tắc (không lưu): `source` (`gap`/`mistakes`), `training_style`, `budget`, `focus[]` kèm `priority`.
- `PUT /goals/{id}/plan` với `{ "week_start"?, "focus": [{metric, phase, puzzle_themes, suggested_count}], "note"? }` (`author = app`); lỗi ràng buộc trả HTTP 400 cùng mã như `save_plan`.
- `GET /goals/{id}/progress?period=week|month|all` = kết quả `get_progress`.
- `GET /improve?goal_id=`: `goal` (mục tiêu đang theo đầu tiên hoặc theo `goal_id`, có thể `null`), `weaknesses` (`source`, `band`, `items[]` có `puzzle_themes`, `examples[]`, `insufficient_data`), `plan`, `review` (`due_count`, `new_waiting`, `total`, `next_due`), `repertoire_weak` (nút repertoire yếu, tốn điểm nhất trước, kèm `line` các nước tới thế cờ, `opening`, tối đa ba ván `examples`), `repertoire` (số nút theo `white`/`black` và `ok`/`weak`/`unchecked`, kèm `min_times`, `min_share`, `max_move`), `puzzles_imported`.

(Số liệu trong ví dụ chỉ minh họa định dạng.)

**`GET /games/{id}/digest?lang=vi|en`** (nguồn cho công cụ `get_game`; `lang` mặc định theo cài đặt):

```json
{ "game_id": 142, "platform": "lichess", "played_at": "2026-12-01T10:00:00Z", "result": "loss", "termination": "checkmate",
  "color": "black", "time_class": "rapid", "time_control": "600+0",
  "players": { "user": { "name": "…", "elo": 1510 }, "opponent": { "name": "…", "elo": 1534 } },
  "opening": { "eco": "B23", "name": "Sicilian Defense: Closed", "left_theory_at_ply": 9 },
  "plies": 80, "analysis_status": "done",
  "turning_points": [ { "ply": 23, "number": "12.", "by": "user", "san": "Nd4", "best_san": "Be7", "phase": "middlegame",
                        "class": "blunder", "wp_drop": 31.5, "motif": "fork" } ],
  "eval_curve": [[10, 20], [20, -40], [23, -310], [40, -900]],
  "user_wp_loss_by_phase": { "opening": 4.2, "middlegame": 38.0, "endgame": 0.0 }, "weakest_phase": "middlegame",
  "user_best_position": { "ply": 18, "number": "9...", "user_win_pct": 55.1 },
  "suggested_questions": [
    { "id": "overview", "ply": null, "text": "Ván này tôi thua vì điểm bước ngoặt nào?" },
    { "id": "mistake:23", "ply": 23, "text": "Vì sao Nd4 ở nước 12. là sai, và Be7 tốt hơn thế nào?" },
    { "id": "opening:9", "ply": 9, "text": "Trong Sicilian Defense: Closed, ở nước 5. người ta thường đi gì và ý tưởng là gì?" },
    { "id": "repeat:fork", "ply": null, "text": "Lỗi fork này tôi có hay mắc không?" },
    { "id": "training", "ply": null, "text": "Tôi nên luyện puzzle gì từ ván này?" } ] }
```

- Tính từ `move_analysis` đã lưu (`backend/engine/digest.py`), lưu ở `game_digests` kèm `DIGEST_VERSION`; tính sẵn sau sự kiện `game_analyzed`, phân tích lại ván thì xóa bản cũ. Ván chưa phân tích chỉ có phần thông tin chung và `analysis_status`.
- `eval_curve`: điểm sau nước đi, góc nhìn người dùng, chặn ở ±`digest.curve_cap_cp` (chiếu hết = ±cap); một điểm mỗi `curve_step_plies` nửa nước, cộng các bước ngoặt và nước cuối.
- `turning_points`: tối đa `digest.turning_points` nước mistake/blunder của **cả hai bên** mất nhiều xác suất thắng nhất, xếp theo thứ tự nước.
- Bản lưu còn trường nội bộ `signals` (sai lầm lớn nhất, bỏ lỡ đòn, sai lầm khi thiếu giờ, motif sai) để chọn câu hỏi; `get_game` không trả trường này. `related_knowledge` để sau khi có M7.
- **Câu hỏi gợi ý** (`backend/coach/questions.py`, mẫu ở `backend/coach/question_bank.{vi,en}.json`): luôn có `overview` (đầu) và `training` (cuối); ở giữa tối đa `questions_max − 2` câu theo thứ tự ưu tiên: `mistake:<ply>` (sai lầm lớn nhất), `missed:<ply>`, `opening:<ply>` (rời lý thuyết trước ply `opening_question_ply`), `middlegame` (giai đoạn mất nhiều nhất), `endgame:<ply>` (từng có xác suất thắng ≥ `metrics.conversion_wp` mà không thắng), `time` (sai lầm khi còn dưới `low_time_fraction` thời gian, hoặc thua do hết giờ), `repeat:<motif>` (motif sai đã gặp ở ván khác). Câu có mã nằm trong `session_notes.asked_questions` của ván bị bỏ (trừ tổng quan và luyện tập).

**Ghi chú nước đi** (cách tổng hợp ở mục Ghi chú nước đi):

- `GET /games/{id}/move-notes` → `[{ "ply", "intent", "confidence", "text", "updated_at" }]` theo `ply`.
- `PUT /games/{id}/move-notes/{ply}` với `{ "intent"?, "confidence"?, "text"? }` → ghi chú đã lưu. Lỗi: `game_not_found`; `not_user_move` (ply không phải nước của người dùng hoặc ngoài ván); `invalid_request` (giá trị `intent`/`confidence` lạ); `invalid_params` (`text` dài quá `notes.max_text_chars`, hoặc cả ba trường đều trống).
- `DELETE /games/{id}/move-notes/{ply}` → `{ "deleted": true|false }`.
- `GET /move-notes/summary?platform=&time_class=&games=` (tham số như `/profile`) → `{ "count", "min_notes", "by_intent": {intent: {n, accuracy, error_rate, good_rate}}, "by_confidence": {...}, "style": {"shares": {intent: share}, "dominant": intent|null}, "insights": [{ "kind", "intent"?, "label"?, "n", "value", "puzzle_themes"? }], "recent": [{ "game_id", "ply", "class", "intent", "confidence", "text" }] }`. `GET /profile` trả cùng khối này ở khóa `move_notes`.

**`GET /benchmarks?time_class=blitz|rapid|classical`** (mặc định `rapid`): trang “Mức chuẩn”. Trả `status` (`ok` / `missing` / `benchmark_mismatch`; khi mismatch vẫn trả số liệu để xem, app không dùng để so sánh), `band_min` của thể thức, `table {installed, built_at, groups, source: live|bundled, sample_source, window_games, engine_version, depth, metrics_version}`, `current {engine_version, depth, metrics_version}`, `time_classes` (thể thức có số liệu), `bands [{band, games}]` (chỉ dải có ván mẫu, tăng dần), `metrics [{metric, phase, dir, values: {band: {p25, median, p75}}}]` theo thứ tự trang Mục tiêu. Giao diện hỏi lại 60 giây một lần; cột dải của mục tiêu đang có (cùng thể thức) được tô màu.

**`GET /profile?platform=all|chesscom|lichess&time_class=blitz|rapid|classical&games=30|100|all`**: trang “Hồ sơ” (cách tính ở mục Trang Hồ sơ). Mặc định `platform=all`, `time_class` = thể thức có nhiều ván đã phân tích nhất (không có thì `rapid`), `games` = `profile.default_games`. Giai đoạn không có nước nào thì giá trị là `null`.

```json
{
  "platform": "chesscom", "time_class": "blitz", "games_requested": 100,
  "window": {"games": 28, "from": "2026-11-02", "to": "2026-12-18"},
  "elo": [{"platform": "chesscom", "current": 1713, "peak": 1760,
           "history": [{"date": "2026-07-01", "rating": 1650}]}],
  "accuracy": {"all": 81.4, "opening": 90.2, "middlegame": 77.5, "endgame": 79.0},
  "move_quality": {
    "all": {"moves": 1012, "best": 402, "good": 471, "inaccuracy": 78, "mistake": 39, "blunder": 22, "blunder_rate": 0.0217},
    "opening": {"...": "..."}, "middlegame": {"...": "..."}, "endgame": {"...": "..."}
  },
  "skills": [{"metric": "blunders_per_game", "phase": "all", "value": 0.79, "low": 0.6, "high": 1.0,
              "sample_games": 28, "dir": -1, "benchmark": {"p25": 0.5, "median": 0.8, "p75": 1.2}}],
  "benchmark": {"status": "ok", "band": "1900-2000"},
  "trend": [{"taken_at": "2026-12-18T18:34:33Z", "metric": "blunders_per_game", "value": 0.8}],
  "results": {"white": {"win": 8, "draw": 1, "loss": 5}, "black": {"win": 6, "draw": 0, "loss": 8}},
  "openings": {"best": [{"family": "Italian Game", "color": "white", "games": 5, "score": 0.8}], "worst": []},
  "mindset": {"top": [{"label": "no_blunder_check", "share": 0.45, "enough": true}]},
  "puzzle_ratings": [{"group": "overall", "rating": 1612, "rd": 80, "attempts": 40}]
}
```

`benchmark.status`: `ok`, `missing` (chưa có bảng), `benchmark_mismatch`, `unsupported` (thể thức không có mức chuẩn, hoặc `platform=all` mà cửa sổ ván trộn hai nền tảng hay có ván nhập tay: Elo hai nền tảng khác thang; `platform=all` mà mọi ván cùng một nền tảng thì so theo nền tảng đó, ghi ở `benchmark.platform`), `no_rating` (chưa có Elo); khác `ok` thì `band` và mọi `skills[].benchmark` là `null`. Tham số sai trả `invalid_request`.

**`GET /games/{id}/chat-pack?lang=vi|en&depth=short|medium|deep&ply=N`**: gói dữ liệu để người dùng chép (hoặc tải file `.md`) rồi dán vào chat AI bất kỳ (claude.ai, ChatGPT, Gemini…), không cần MCP hay API key. `lang` và `depth` mặc định theo cài đặt (`coach_prefs.explain_depth`); có `ply` thì chỉ gói một nước.

```json
{ "scope": "game", "game_id": 142, "language": "vi", "depth": "medium",
  "instructions": "Bạn là huấn luyện viên cờ vua cá nhân…",
  "game": { "…": "game digest, không có signals" },
  "pgn": "[White \"…\"]\n…\n1. e4 d5 … 1-0",
  "moves": [ { "…": "kết quả explain_move", "fen_before": "r1b2rk1/… b - - 6 13", "clock_ms": 162700 } ],
  "suggested_questions": [ { "id": "overview", "ply": null, "text": "…" } ] }
```

- `instructions`: nội dung `backend/coach/rules/chat_pack.{lang}.md` (bỏ dòng `[rules_version: N]`): quy tắc rút gọn cho trường hợp AI không gọi được công cụ: chỉ dùng số liệu trong gói, thiếu thì đề nghị người dùng chép thêm nước đó.
- `moves` (`scope: "game"`): tối đa `digest.chat_pack_moves` nước của người dùng là mistake/blunder hoặc bỏ lỡ đòn, chọn theo `wp_drop` lớn nhất rồi xếp theo thứ tự nước; mỗi nước là kết quả `explain_in_game` (cùng dữ liệu với `explain_move`) cộng `fen_before` và `clock_ms` (nếu có). `coach_prefs.show_mindset = false` thì bỏ `mindset`. Ván chưa phân tích: `moves` rỗng, không có `suggested_questions`.
- `scope: "move"`: `moves` chỉ có nước `ply` (của bên nào cũng được), không có `suggested_questions`; `ply` ngoài ván trả `invalid_ply`.
- Backend chỉ gom dữ liệu; giao diện dựng markdown theo ngôn ngữ (`frontend/src/lib/chatPack.ts`), dùng chung cách diễn đạt sự kiện với bảng Giải thích (`lib/explain.ts`).

**`GET /games/{id}/notes`**: ghi chú phiên hỏi đáp của ván, mới nhất trước: `[{ "id", "created_at", "summary", "lessons": [...], "review_plies": [...], "source": "claude" }]`. Trang ván hiện các ghi chú này cùng nút “Hỏi về ván này” (chép câu mở đầu “Phiên hỏi đáp ván #id”) và danh sách câu hỏi gợi ý (bấm: nhảy tới nước liên quan và chép câu hỏi). `POST` (ghi chú tay trong app) để sau.

**Công cụ MCP `lookup_knowledge`:**

```json
// input
{ "fen": "r1bqkbnr/pp1ppppp/2n5/2p5/4P3/2N5/PPPP1PPP/R1BQKBNR w KQkq - 2 3", "parts": ["opening", "stats", "books"], "elo_band": "1400-1600" }
// output (đã cắt theo ngân sách)
{ "opening": { "eco": "B23", "name": "Sicilian Defense: Closed", "in_book": true, "in_repertoire": true,
               "repertoire": { "move_san": "g3", "times": 7, "share": 0.88, "score": 0.57, "engine_ok": true, "best_san": null } },
  "stats": { "source": "lichess", "rating_band": "1400-1600", "moves": [
    { "san": "g3", "games": 15230, "white": 0.48, "draw": 0.05, "black": 0.47 } ], "user": { "games": 6, "score": 0.33 } },
  "books": [ { "source": "Tên sách, chương 3, tr. 41", "text": "… tối đa 250 từ …" } ],
  "truncated": false }
```

**Công cụ MCP `save_plan`** (lỗi ràng buộc giúp Claude tự sửa):

```json
// input
{ "goal_id": 3, "week_start": "2026-12-14", "focus": [
  { "metric": "blunders_per_game", "phase": "middlegame", "puzzle_themes": ["fork", "middlegame"], "suggested_count": 120 },
  { "metric": "conversion_rate", "phase": "endgame", "puzzle_themes": ["rookEndgame"], "suggested_count": 60 } ] }
// output (số phút mỗi puzzle lấy từ settings, mặc định 2; quỹ = minutes_per_week của mục tiêu trừ thời gian ôn thẻ đến hạn ước tính)
{ "error": { "code": "plan_over_budget", "message": "180 bài ≈ 360 phút, vượt quỹ 300 phút/tuần" } }
```

**Công cụ MCP `explain_move`** (`backend/tools/explain_tool.py`; mỗi trường ứng với một mục của Mẫu giải thích một nước đi, `docs/coach-rules.md` mục 4.1; trường không có dữ liệu thì bỏ hẳn, không trả mảng rỗng giả):

```json
// input: nước thứ ply của ván, hoặc fen + move (UCI hoặc SAN)
{ "game_id": 142, "ply": 24, "depth": "medium" }
// output (số liệu minh họa)
{ "game_id": 142, "ply": 24, "analyzed": true,
  "move": { "san": "Nd4", "uci": "c6d4", "number": "12..." }, "by": "user",
  "phase": "middlegame", "class": "blunder", "wp_before": 48.0, "wp_after": 17.0,
  "motifs": ["kingsideAttack"],
  "best_lines": [ { "san": ["h6", "Re1", "Nd4", "Nxd4", "cxd4"], "wp": 48.0 } ],
  "layers": {
    "direct":   [ { "type": "attacks", "piece": "n", "from": "c6", "to": "d4", "target": { "piece": "B", "square": "e2" } } ],
    "tactical": { "refutation": { "san": ["Bxh7+", "Kxh7", "Qh5+", "Kg8", "Ng5"], "motifs": ["kingsideAttack"] } },
    "positional": { "deltas": [ { "type": "king_shield_weakened", "side": "own", "before": 3, "after": 2 } ] },
    "plan":     [ { "piece": "Bc8", "target": "e6" }, { "idea": "rook_to_open_file", "files": ["c"] } ] },
  "mindset": { "label": "no_blunder_check", "confidence": "high",
               "phrasing": "Có thể bạn đã chưa kiểm tra nước đáp của đối thủ trước khi đi",
               "question": "Sau nước này, đối thủ có chiếu, ăn quân hay đe dọa gì?",
               "habit": "Trước khi đi, liệt kê mọi nước chiếu, ăn quân và đe dọa của đối thủ…",
               "evidence": { "refutation_first": "Bxh7+" }, "ask_first": true },
  "training": { "retry_ply": 24, "puzzle_themes": ["kingsideAttack"] },
  "source": { "engine": "Stockfish 19", "depth": 16, "lines_depth": 20 },
  "presentation": { "template": "move_explanation_v1", "sections": [0,1,2,3,4,6,7,9,10,11], "variant": "mistake", "depth": "medium" } }
```

- **Biến thể** (`presentation.variant`): `mistake` (inaccuracy/mistake/blunder của người dùng), `missed_tactic`, `good` (nước tốt của người dùng sau khi rời lý thuyết), `opponent` (nước của đối thủ), `theory` (nước của người dùng còn trong cây `chess-openings`; kèm `opening`). Với chế độ FEN chỉ có `mistake` hoặc `good`, góc nhìn là bên đi (`pov: "side_to_move"`).
- **`presentation.sections`** = mục theo độ sâu (ngắn 0,1,3,4,9,10,11; vừa thêm 2,6,7; sâu thêm 5,8) ∩ mục của biến thể (nước tốt 0,1,3,6,7; nước của đối thủ 0,2,3,4,9; lý thuyết 0,1,6,7) ∩ mục có dữ liệu. Dữ liệu của mục không trình bày bị bỏ khỏi kết quả để gọn. Mục 1 (tóm tắt) do người giảng tổng hợp từ các mục còn lại.
- Xác suất thắng (`wp_*`, `best_lines[].wp`) theo góc nhìn người dùng. `class` là phân loại đã lưu.
- **Tầng 2** (`tactical`): `refutation` (biến phạt của đối thủ), `missed` (đòn bị bỏ lỡ), `proof` (biến chứng minh nước tốt); tối đa `explain.line_plies` nửa nước.
- **Mục 4** với nước của đối thủ là cách chống tốt nhất cho người dùng (từ phân tích nước kế tiếp).
- **Tầng 4** (`plan`, `backend/tactics/plan.py`): tối đa 3 nước quân của người dùng trong biến tốt nhất (sau nước tốt nhất; với nước của đối thủ thì sau nước đó), cộng tối đa 3 ý tưởng từ đặc trưng thế cờ: `castle`, `rook_to_open_file`, `push_passed_pawn`, `target_weak_pawns`, `attack_king`, `improve_king_safety`, `keep_outpost`.
- **Tầng 5** (`principle`): tối đa 2 mã nguyên tắc rút theo quy tắc từ motif, sự kiện tầng 1, nhãn tư duy và tầng 3, mỗi mã kèm chủ đề puzzle (`PRINCIPLE_THEMES`).
- **Mục 9** (`mindset`): nhãn và độ tin cậy đã lưu, câu giả thuyết, câu hỏi lẽ ra phải tự hỏi, thói quen để tập (văn bản ở `backend/coach/mindset_text.{vi,en}.json`, theo ngôn ngữ cài đặt), bằng chứng có cấu trúc. Với nước của đối thủ: `{"question": …, "for": "opponent_move"}`.
- Chế độ FEN chạy Stockfish (tối đa `tools.engine_time_s` mỗi thế cờ, cache theo FEN); không có nhãn tư duy vì thiếu ngữ cảnh ván. `puzzle_rating` và `card_created` trong `training` có từ giai đoạn 5.

### Study

| API | Nội dung |
| --- | --- |
| `GET /study` | `topics[]` (điểm, số bài học xong/đã vững), `lessons[]` (bài khai cuộc xếp liền theo nhóm; kèm `progress`, `opening` {`group`, `first_move`, `character`}, `repertoire_times`, `impact` trước/sau khi học), `due_count`, `activity`, `history` |
| `GET /study/recommendations?limit=` | `personalized`, `games`, `items[]` (`lesson_id`, `reasons[]` có `kind` và số liệu, `prerequisite_for`) |
| `GET /study/lessons/{id}` | Bài giảng và bài tập, không kèm đáp án |
| `GET /study/quiz?topics=&count=` | `questions[]` ngẫu nhiên, không kèm đáp án |
| `POST /study/quiz/answer` | `id`, `choice` (null = xem đáp án) → `correct`, `answer`, `explanation` |
| `GET /study/drills` | `quiz_count`, `coords_seconds`, `stats[]` theo `kind` và `variant` (số lượt, kỷ lục, tổng đúng) |
| `POST /study/drills` | `kind`, `variant`, `correct`, `total`, `seconds` → `best`, `record` |
| `GET /study/due` | `due_count`, `exercises[]` đến hạn ôn |
| `POST /study/lessons/{id}/dismiss` | Ẩn khỏi gợi ý `study.dismiss_days` ngày |
| `POST /study/exercises/{id}/answer` | `answer` (null = xem đáp án), `tries`, `hint`, `source`, `seconds` → `correct`, `final`, `solution`, `explanation`, `score`, `progress` |
| `POST /study/exercises/{id}/move` | Cho `playout`/`line`: `moves[]` đã đi, `move` → `status` (`continue`/`done`/`failed`/`other_theory`), `reply`, `good_moves`, `method`, `notes`; không chấm được thì 503 `study_no_judge` |

## Log, xử lý lỗi, cấu hình và test

### Log

- Thư viện `logging` của Python, định dạng JSON mỗi dòng, ghi vào `%LOCALAPPDATA%\ChessCoach\logs\app.log` (xoay vòng 5 file × 5 MB). MCP server ghi `mcp.log` riêng; Claude Desktop cũng giữ log stderr của nó tại `%APPDATA%\Claude\logs`.
- Mỗi dòng có `ts`, `level`, `module`, `event`, `request_id`; lời gọi công cụ ghi thêm `tool`, `ms`, `est_tokens` (đồng thời vào bảng `tool_log`).
- Không bao giờ ghi API key, token, nội dung sách vào log.
- Trang Cài đặt có nút “Mở thư mục log” và “Xuất gói chẩn đoán” (log + phiên bản + cấu hình đã bỏ bí mật).

### Xử lý lỗi

| Tình huống | Cách xử lý |
| --- | --- |
| Stockfish treo hoặc thoát | Watchdog phát hiện qua timeout, khởi động lại tiến trình, chạy lại yêu cầu một lần; lỗi lặp lại thì báo trên UI |
| API ngoài lỗi (Chess.com, Lichess) | Thử lại với giãn cách tăng dần (1, 2, 4, 8 giây, tối đa 5 lần); 429 thì tôn trọng `Retry-After`; job chuyển `failed` kèm `last_error`, tự xếp lại lần đồng bộ sau |
| Job nền lỗi | Tăng `attempts`, đặt `run_after`; quá 3 lần thì dừng và hiển thị trong trang Trạng thái |
| Công cụ MCP nhận tham số sai | Trả lỗi theo định dạng chung với mã rõ ràng để Claude tự sửa; không ném ngoại lệ thô |
| App chưa mở khi Claude gọi | MCP server trả `app_not_running` kèm câu “Hãy mở ChessCoach” |
| LLM API lỗi hoặc vượt chi phí (M12) | Hiện lỗi trong khung chat (`llm_auth`, `llm_rate_limited`, `llm_refused`…), câu hỏi được giữ trong ô nhập; chạm ngưỡng tháng thì trả `llm_budget_exceeded` tới khi người dùng nâng ngưỡng hoặc sang tháng |
| Migration lỗi | Rollback, khôi phục từ bản sao lưu, báo lỗi rõ ràng trước khi mở UI |

### Cấu hình

| Nguồn | Nội dung |
| --- | --- |
| `settings` (SQLite) | Username Chess.com/Lichess, ngôn ngữ (vi/en), giao diện (dark/light/system), chế độ hỏi đáp, bộ lọc puzzle, ngưỡng phân loại nước, trọng số kỹ năng, số phút ước tính mỗi puzzle, giới hạn chi phí M12 |
| Windows Credential Manager (`keyring`) | Token Lichess, API key của M12 |
| `config.toml` cạnh file chạy | Giá trị kỹ thuật ít khi đổi: số luồng và Hash Stockfish, độ sâu đo chỉ số (phải trùng với bảng mức chuẩn), độ sâu biến hiển thị, ngân sách token của từng công cụ, chu kỳ đồng bộ |
| `runtime.json` | Cổng và token hiện tại, do app ghi lúc khởi động, MCP server đọc |

### Chiến lược test

| Lớp | Kiểm tra gì | Cách làm |
| --- | --- | --- |
| Unit test | Nhận diện motif, trích đặc trưng thế cờ, gắn nhãn tư duy, phân loại nước, chia giai đoạn, tính chỉ số, FSRS, ràng buộc kế hoạch, cắt kết quả theo ngân sách | `pytest`; bộ thế cờ mẫu có đáp án (mỗi motif ít nhất 10 thế, lấy từ puzzle Lichess có nhãn tương ứng) |
| Tích hợp engine | Phân tích, hủy phân tích, watchdog | Chạy Stockfish thật với độ sâu thấp để test nhanh |
| Tích hợp API ngoài | Adapter Chess.com, Lichess | Ghi lại response mẫu (fixture), không gọi mạng trong CI |
| Hợp đồng API | Request/response đúng schema | Test qua `httpx` với app FastAPI; so với schema OpenAPI |
| Công cụ MCP | 17 công cụ trả đúng định dạng và đúng ngân sách token | MCP client trong test gọi qua stdio; kiểm tra kích thước kết quả |
| Chất lượng lời giảng | Claude/M12 nêu đúng nước, không bịa biến | Bộ 20 thế cờ mẫu từ ván thật; chạy thủ công mỗi khi đổi hướng dẫn hoặc công cụ; kiểm tra tự động mọi nước SAN trong câu trả lời có hợp lệ và có trong kết quả công cụ |
| Đóng gói | Bộ cài chạy trên máy sạch | Cài thử trên Windows 10 và Windows 11 (máy ảo), có và không có AVX2 |
