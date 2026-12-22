# Hướng dẫn đóng gói và cài đặt ChessCoach

Tài liệu cho hai người: **người đóng gói** (có mã nguồn, tạo bản cài) và **người dùng** (nhận bản đã đóng gói, chạy trên máy mới). Chỉ hỗ trợ Windows 10/11 64-bit.

---

## Phần A — Người đóng gói: tạo bản phát hành

### A1. Chuẩn bị máy build (một lần)

| Cần cài | Phiên bản | Ghi chú |
|---|---|---|
| Python | 3.15 (64-bit, bản thường, không phải free-threaded) | Thêm vào PATH khi cài |
| Node.js | LTS (đang dùng 24.x) | Để build giao diện React |
| Git | bất kỳ | |

```powershell
cd C:\Projects\Chessy-coach
py -3.15 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev,package]"
cd frontend; npm ci; cd ..
.venv\Scripts\python.exe -m tools.fetch_assets      # tải Stockfish vào assets\stockfish
```

> Lưu ý khi chạy test frontend trên Windows: mở terminal ở `C:\...` (chữ **C hoa**). Nếu đường dẫn
> làm việc là `c:\...` (chữ thường, thường gặp khi mở từ một số công cụ), Vitest nạp module hai lần và
> báo lỗi “Vitest failed to find the current suite”.

### A2. Kiểm tra trước khi đóng gói

```powershell
.venv\Scripts\python.exe -m pytest backend\tests -q
.venv\Scripts\python.exe -m ruff check backend; .venv\Scripts\python.exe -m mypy backend
cd frontend; npx tsc -b; npx eslint src; npm test; cd ..
```

### A3. Bảng mức chuẩn (tùy chọn nhưng nên có)

Trang **Hồ sơ** và trang **Cải thiện** so sánh chỉ số với người chơi Lichess cùng dải Elo. Dữ liệu này
nằm ở `assets\benchmarks.sqlite`, do `tools.benchmark_builder` tạo (mất nhiều giờ CPU). Nếu file
có mặt lúc build, nó được đóng gói kèm; nếu không, app vẫn chạy nhưng hiện “chưa có dữ liệu so sánh”.

```powershell
.venv\Scripts\python.exe -m tools.benchmark_builder status          # xem tiến độ
.venv\Scripts\python.exe -m tools.benchmark_builder build           # ghi assets\benchmarks.sqlite
```

### A4. Build

Đóng app ChessCoach đang chạy (file `.exe` cũ bị khóa thì PyInstaller không ghi đè được), rồi:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

Kết quả: thư mục `dist\ChessCoach\` (~170 MB) gồm

- `ChessCoach.exe` — app (cửa sổ desktop, server chạy nền ở `127.0.0.1`).
- `chesscoach-mcp.exe` — cầu nối cho Claude Desktop (MCP qua stdio).
- `_internal\` — Python runtime, giao diện đã build, migration, quy tắc coach, Stockfish, danh mục khai cuộc, `benchmarks.sqlite` (nếu có).

### A5. Phát hành

Nén **cả thư mục** `dist\ChessCoach` thành `ChessCoach-<phiên bản>.zip` và gửi đi. Không gửi kèm
thư mục dữ liệu `%LOCALAPPDATA%\ChessCoach` của bạn (chứa ván cờ, token, cài đặt cá nhân).

Không có trình cài đặt (installer) và chưa ký số: Windows SmartScreen có thể cảnh báo lần chạy đầu
(“More info” → “Run anyway”). Đề xuất bổ sung installer/ký số ở `docs/architecture-proposals.md`.

---

## Phần B — Người dùng: cài trên máy mới

### B1. Cần gì trên máy?

| Thành phần | Cần cài thêm? |
|---|---|
| Python, Node.js, Stockfish | **Không** — đã nằm trong bản đóng gói |
| Microsoft Edge WebView2 Runtime | Windows 11: có sẵn. Windows 10: thường có sẵn; nếu app mở ra cửa sổ trắng hoặc báo lỗi, cài “WebView2 Runtime (Evergreen)” từ Microsoft |
| Claude Desktop | Chỉ khi muốn dùng AI coach (tùy chọn) |
| Mạng Internet | Để đồng bộ ván từ Lichess/Chess.com và tải kho puzzle; phân tích Stockfish chạy offline |

Cấu hình gợi ý: CPU 4 nhân trở lên, RAM 8 GB, ổ trống ≥ 3 GB (kho puzzle Lichess ~1.5 GB sau khi nạp).

### B2. Cài và chạy

1. Giải nén `ChessCoach-<phiên bản>.zip` vào một thư mục cố định, ví dụ `C:\Apps\ChessCoach`
   (không để trong `Downloads` rồi xoá — đường dẫn này được ghi vào cấu hình Claude Desktop).
2. Chạy `ChessCoach.exe`. Tuỳ chọn: tạo lối tắt Desktop (chuột phải → Send to → Desktop).
3. Lần đầu app tạo thư mục dữ liệu `%LOCALAPPDATA%\ChessCoach` (database, nhật ký, `runtime.json`).

### B3. Thiết lập lần đầu (trong app, trang **Cài đặt**)

1. **Tài khoản**: nhập username Lichess và/hoặc Chess.com → đồng bộ. App tải ván rồi phân tích dần
   bằng Stockfish (chạy nền; ván mở xem được ưu tiên).
2. **Token Lichess** (không bắt buộc): giúp tải nhanh hơn. Token được lưu trong Windows Credential
   Manager (keyring), không nằm trong file. Trên máy mới phải nhập lại.
3. **Kho puzzle**: trang **Puzzle** → “Nạp kho puzzle”. Tải ~300 MB rồi nạp vào database (vài phút
   đến vài chục phút tuỳ máy). Nếu tắt app giữa chừng, lần mở sau sẽ **tự chạy tiếp** từ chỗ dừng.

### B4. Kết nối Claude Desktop (tuỳ chọn)

1. Cài và đăng nhập Claude Desktop.
2. Trong ChessCoach: **Cài đặt → Claude** → “Chép cấu hình MCP”. Đoạn chép được trỏ tới
   `chesscoach-mcp.exe` trong thư mục đã giải nén.
3. Mở file cấu hình Claude Desktop (Claude Desktop: Settings → Developer → Edit Config) và dán vào mục
   `"mcpServers"`. Vị trí file:
   - Bản cài thường: `%APPDATA%\Claude\claude_desktop_config.json`
   - Bản Microsoft Store/MSIX: nằm trong thư mục dữ liệu riêng của Claude (dùng nút “Edit Config” để mở đúng file).
4. Khởi động lại Claude Desktop. Tạo Project “Huấn luyện cờ”, dán “hướng dẫn Project” (nút “Chép hướng
   dẫn Project”) vào Project instructions. Khi app cập nhật quy tắc coach (`rules_version` tăng), chép lại.
5. ChessCoach phải **đang chạy** khi chat với Claude (MCP đọc cổng + token phiên từ `runtime.json`).

### B5. Chuyển dữ liệu từ máy cũ (tuỳ chọn)

Đóng ChessCoach ở cả hai máy, rồi chép `%LOCALAPPDATA%\ChessCoach\chesscoach.db` (và các file
`chesscoach.db-wal`, `-shm` nếu có) sang cùng vị trí trên máy mới. Những thứ **không** đi theo file
database và phải thiết lập lại: token Lichess (Credential Manager), cấu hình Claude Desktop.

### B6. Cập nhật lên bản mới

Đóng app → giải nén bản mới đè lên thư mục cũ (hoặc thư mục mới cùng đường dẫn) → mở app. Database tự
nâng cấp (migration); trước khi nâng cấp app tự sao lưu thành `chesscoach.db.bak-<phiên bản>` cạnh file gốc (có thể xoá khi app đã chạy ổn). Nếu đổi đường dẫn thư
mục, chép lại cấu hình MCP vào Claude Desktop.

### B7. Gỡ cài đặt

Xoá thư mục app; xoá `%LOCALAPPDATA%\ChessCoach` nếu muốn bỏ cả dữ liệu; xoá mục `chess-coach` trong
cấu hình Claude Desktop; xoá thông tin đăng nhập “ChessCoach” trong Credential Manager.

### B8. Sự cố thường gặp

| Hiện tượng | Cách xử lý |
|---|---|
| Lần mở đầu sau khi cập nhật hiện “Đang khởi động… Đừng đóng cửa sổ” vài phút | Bình thường: app đang sao lưu và nâng cấp database (lâu hơn khi đã nạp kho puzzle). Đóng cửa sổ lúc này sẽ huỷ nâng cấp và lần sau phải làm lại từ đầu |
| Mở app không thấy cửa sổ / cửa sổ trắng | Cài WebView2 Runtime; xem nhật ký `%LOCALAPPDATA%\ChessCoach\logs\app.log` |
| “App đang chạy” khi mở lần hai | Chỉ cho chạy một phiên bản; tìm cửa sổ cũ hoặc tắt `ChessCoach.exe` trong Task Manager |
| Claude không thấy công cụ chess-coach | Kiểm tra đường dẫn `chesscoach-mcp.exe` trong cấu hình, khởi động lại Claude Desktop, ChessCoach phải đang chạy |
| Nạp puzzle dừng | Mở lại app (tự chạy tiếp) hoặc bấm “Tiếp tục nạp” ở trang Puzzle |
| Máy nóng/chậm khi mới đồng bộ | Stockfish đang phân tích các ván vừa đồng bộ; để chạy xong (muốn máy mát hơn: giảm `threads_background`, xem B9) |

### B9. Tuỳ chỉnh nâng cao (không bắt buộc)

Mọi ngưỡng và tham số kỹ thuật nằm trong `_internal\backend\core\default_config.toml`. Để ghi đè
mà không sửa file gốc, tạo `_internal\config.toml` chỉ chứa các khoá muốn đổi (cùng tên mục), ví dụ:

```toml
[engine]
threads_background = 2   # Stockfish phân tích nền dùng 2 luồng (mặc định: số nhân - 2)
```

File này bị ghi đè khi giải nén bản mới đè lên — sao lưu nếu có tuỳ chỉnh.
