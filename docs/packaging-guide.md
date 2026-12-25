# Hướng dẫn đóng gói và cài đặt ChessCoach

Tài liệu cho hai người: **người đóng gói** (có mã nguồn, tạo bản cài) và **người dùng** (nhận bản đã đóng gói, chạy trên máy mới). Hỗ trợ Windows 10/11 64-bit và macOS 12+ trên Apple Silicon (M1 trở lên). Bản macOS: xem A6 và B10.

---

## Phần A — Người đóng gói: tạo bản phát hành

### A1. Chuẩn bị máy build (một lần)

| Cần cài | Phiên bản | Ghi chú |
|---|---|---|
| Python | 3.15 (64-bit, bản thường, không phải free-threaded) | Thêm vào PATH khi cài |
| Node.js | LTS (đang dùng 24.x) | Để build giao diện React |
| Git | bất kỳ | |
| Inno Setup | 6.x | Tạo trình cài: `winget install JRSoftware.InnoSetup` |
| GitHub CLI | bất kỳ | Đăng bản phát hành: `winget install GitHub.cli`, rồi `gh auth login` |

```powershell
cd C:\Projects\Chessy-coach
py -3.15 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev,package]"
cd frontend; npm ci; cd ..
.venv\Scripts\python.exe -m tools.fetch_assets      # tải Stockfish vào assets\stockfish
```

Phiên bản app chỉ khai ở một chỗ: `__version__` trong `backend/__init__.py` (`pyproject.toml` đọc từ đó).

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
nằm ở `assets\benchmarks.sqlite` (có trong git), do `tools.benchmark_builder` tạo (mất nhiều giờ CPU).
Nếu file có mặt lúc build, nó được đóng gói kèm; nếu không, app vẫn chạy nhưng hiện “chưa có dữ liệu so
sánh”. Dựng lại bảng thì commit file mới trước khi phát hành.

Trên máy đang chạy công cụ dựng bảng, app không cần đóng gói lại để thấy số mới: `analyse` (mỗi
`benchmark.publish_every` ván) và `build` chép bảng vào `%LOCALAPPDATA%\ChessCoach\benchmarks.sqlite`, app
ưu tiên file này hơn bảng đóng gói. Xem bảng ở trang **Mức chuẩn** (p25/trung vị/p75 theo dải, từng thể thức).

```powershell
.venv\Scripts\python.exe -m tools.benchmark_builder status          # xem tiến độ
.venv\Scripts\python.exe -m tools.benchmark_builder build           # ghi assets\benchmarks.sqlite
```

### A4. Build

Đóng app ChessCoach đang chạy (file `.exe` cũ bị khóa thì PyInstaller không ghi đè được), rồi:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

Kết quả:

- `dist\ChessCoach\` (~170 MB): `ChessCoach.exe` (cửa sổ desktop, server chạy nền ở `127.0.0.1`),
  `chesscoach-mcp.exe` (cầu nối Claude Desktop, MCP qua stdio), `LICENSE`, `THIRD_PARTY_NOTICES.txt`
  (giấy phép mọi thư viện Python/npm đi kèm, do `tools.third_party_notices` sinh) và `_internal\`
  (Python runtime, giao diện, migration, quy tắc coach, Stockfish, danh mục khai cuộc, `benchmarks.sqlite`, SDK của ba hãng AI cho chat trong app).
- `dist\ChessCoach-Setup-<phiên bản>.exe`: trình cài Inno Setup (`packaging\installer.iss`). Bỏ qua nếu
  máy chưa có Inno Setup, hoặc khi chạy `build.ps1 -NoInstaller`.

Bản build không chứa dữ liệu cá nhân: ván cờ, cài đặt, token nằm ở `%LOCALAPPDATA%\ChessCoach` (và
Credential Manager) của máy build, không nằm trong `dist\`. Máy mới mở app lần đầu với dữ liệu trống.

### A5. Phát hành và cập nhật

```powershell
powershell -ExecutionPolicy Bypass -File packaging\release.ps1 -Version 0.2.0 -Notes "Những thay đổi chính"
```

Script kiểm tra (pytest, ruff, mypy, tsc, eslint, npm test), ghi phiên bản mới vào `backend/__init__.py`,
build, commit “Phát hành v0.2.0”, gắn tag `v0.2.0`, push, rồi tạo GitHub Release đính kèm trình cài.
GitHub tự đính kèm mã nguồn của tag, đáp ứng yêu cầu cung cấp mã nguồn của GPL.

App của người dùng gọi `GET https://api.github.com/repos/<repo>/releases/latest` mỗi lần mở (mục
`[updates]` trong config). Có bản mới thì hiện banner “Cập nhật ngay”: app tải trình cài vào
`%LOCALAPPDATA%\ChessCoach\updates`, kiểm SHA-256 (GitHub cung cấp), hiện phần trăm tải, chạy trình cài không hiện cửa sổ
(`/VERYSILENT`) rồi tự đóng. Trình cài thay file, mở lại app và app báo “Đã cập nhật thành công”; dữ liệu không bị đụng tới, database tự migration như B6.

Quy ước bắt buộc để updater nhận ra bản mới: tag `vX.Y.Z` (không phải pre-release), asset tên đúng
`ChessCoach-Setup-X.Y.Z.exe`. Không xoá hay sửa Release cũ đã có người tải.

Trình cài chưa ký số: Windows SmartScreen cảnh báo lần chạy đầu (“More info” → “Run anyway”). Cập nhật
từ trong app thường không bị hỏi lại. Ký số: xem `docs/architecture-proposals.md` (P5).

### A6. Bản macOS

PyInstaller không build chéo được, nên bản macOS do GitHub Actions build trên máy Mac của GitHub
(`.github/workflows/release-macos.yml`, miễn phí với repo public). Không cần làm gì thêm: khi
`release.ps1` đăng Release `vX.Y.Z`, workflow tự chạy từ đúng tag đó. Nó chạy pytest và npm test trên
macOS, rồi `packaging/build_macos.sh`, và đính kèm `ChessCoach-macOS-X.Y.Z.dmg` vào cùng Release sau
khoảng 15–20 phút. Theo dõi: `gh run list --workflow release-macos.yml` hoặc tab **Actions**. Workflow
lỗi thì sửa, rồi chạy lại tay (Actions → Release macOS → Run workflow, nhập tag) mà không cần tag mới,
miễn là bản sửa không đụng tới mã của tag. Nếu cần sửa mã thì phát hành bản vá `X.Y.(Z+1)`.

- Kiến trúc: arm64 (Apple Silicon). Mac Intel chưa có bản dựng sẵn. Stockfish đóng gói là bản
  universal, nên muốn hỗ trợ Intel chỉ cần thêm một job chạy trên runner Intel.
- Build tay trên máy Mac: cài Python 3.15 và Node 24, rồi
  `python3 -m pip install -e ".[dev,package]" && (cd frontend && npm ci) && bash packaging/build_macos.sh`.
- Chữ ký: app chỉ được ký ad-hoc (không có Apple Developer ID, 99 USD/năm), chưa notarize, nên
  Gatekeeper chặn lần mở đầu (xem B10). Có Developer ID thì thêm bước `codesign` + `xcrun notarytool`
  vào workflow là hết cảnh báo.
- Cập nhật: app trên macOS không tự cài đè. Khi Release có `ChessCoach-macOS-X.Y.Z.dmg` (tiền tố
  `updates.macos_asset_prefix`), banner hiện link **Tải bản mới** tới trang Release.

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

1. Tải `ChessCoach-Setup-<phiên bản>.exe` ở https://github.com/WilliamDang257/chessy-coach/releases/latest.
2. Chạy file cài (không cần quyền Admin). SmartScreen cảnh báo thì bấm “More info” → “Run anyway”.
   App được cài vào `%LOCALAPPDATA%\Programs\ChessCoach`, có lối tắt Start Menu và Desktop, rồi tự mở.
3. Lần đầu app tạo thư mục dữ liệu `%LOCALAPPDATA%\ChessCoach` (database, nhật ký, `runtime.json`).

### B3. Thiết lập lần đầu (trong app, trang **Cài đặt**)

1. **Tài khoản**: nhập username Lichess và/hoặc Chess.com → đồng bộ. App tải ván rồi phân tích dần
   bằng Stockfish (chạy nền; ván mở xem được ưu tiên).
2. **Token Lichess** (không bắt buộc): giúp tải nhanh hơn. Token được lưu trong Windows Credential
   Manager (keyring), không nằm trong file. Trên máy mới phải nhập lại.
3. **Kho puzzle**: trang **Puzzle** → “Nạp kho puzzle”. Tải ~300 MB rồi nạp vào file riêng `puzzles.sqlite`, khoảng 2,4 GB (vài phút
   đến vài chục phút tuỳ máy). Nếu tắt app giữa chừng, lần mở sau sẽ **tự chạy tiếp** từ chỗ dừng.

### B4. Hỏi đáp với AI (tuỳ chọn)

**Chat ngay trong app** (không cần Claude Desktop): **Cài đặt → Hỏi đáp với AI** → “Chat ngay trong app”, chọn
hãng (Anthropic, OpenAI, Google) và model, dán API key của bạn, đặt giới hạn chi phí tháng. Key nằm trong kho bí
mật của hệ điều hành. Phí tính vào tài khoản API của bạn; con số trong app là ước tính.

**Claude Desktop, cách nhanh:** cài và đăng nhập Claude Desktop, rồi bấm **Cài đặt → “Cài vào Claude Desktop”** và
bấm Install trong Claude Desktop. Sau đó làm bước 4 và 5 dưới đây.

**Claude Desktop, cấu hình tay:**

1. Cài và đăng nhập Claude Desktop.
2. Trong ChessCoach: **Cài đặt → Claude** → “Chép cấu hình MCP”. Đoạn chép được trỏ tới
   `chesscoach-mcp.exe` trong thư mục cài (`%LOCALAPPDATA%\Programs\ChessCoach`).
3. Mở file cấu hình Claude Desktop (Claude Desktop: Settings → Developer → Edit Config) và dán vào mục
   `"mcpServers"`. Vị trí file:
   - Bản cài thường: `%APPDATA%\Claude\claude_desktop_config.json`
   - Bản Microsoft Store/MSIX: nằm trong thư mục dữ liệu riêng của Claude (dùng nút “Edit Config” để mở đúng file).
4. Khởi động lại Claude Desktop. Tạo Project “Huấn luyện cờ”, dán “hướng dẫn Project” (nút “Chép hướng
   dẫn Project”) vào Project instructions. Khi app cập nhật quy tắc coach (`rules_version` tăng), chép lại.
5. ChessCoach phải **đang chạy** khi chat với Claude (MCP đọc cổng + token phiên từ `runtime.json`).

### B5. Chuyển dữ liệu từ máy cũ (tuỳ chọn)

Đóng ChessCoach ở cả hai máy, rồi chép `%LOCALAPPDATA%\ChessCoach\chesscoach.db` (và các file
`chesscoach.db-wal`, `-shm` nếu có) sang cùng vị trí trên máy mới. Kho puzzle nằm ở `puzzles.sqlite`: chép theo, hoặc bỏ qua
rồi nạp lại trong app. Những thứ **không** đi theo file
database và phải thiết lập lại: token Lichess và API key (Credential Manager), cấu hình Claude Desktop.

### B6. Cập nhật lên bản mới

Khi có bản mới, app hiện banner đầu trang: bấm **Cập nhật ngay**. App tải trình cài, tự đóng, cài đè rồi
mở lại (khoảng một phút). Bấm “Để sau” thì banner hiện lại ở lần mở sau. Kiểm tra thủ công: **Cài đặt →
Giới thiệu → Kiểm tra cập nhật**. Cách khác: tải trình cài mới ở trang Releases và chạy, kết quả như nhau.

Database tự nâng cấp (migration); trước khi nâng cấp app tự sao lưu thành `chesscoach.db.bak-<phiên bản>`
cạnh file gốc. Nâng cấp thành công thì app chỉ giữ bản sao lưu vừa tạo và tự xoá các bản cũ hơn. Đường dẫn cài không đổi giữa các bản nên cấu hình MCP trong
Claude Desktop vẫn dùng được.

### B7. Gỡ cài đặt

Windows Settings → Apps → ChessCoach → Uninstall (trình gỡ giữ nguyên dữ liệu); xoá `%LOCALAPPDATA%\ChessCoach` nếu muốn bỏ cả dữ liệu; xoá mục `chess-coach` trong
cấu hình Claude Desktop; xoá thông tin đăng nhập “ChessCoach” trong Credential Manager.

### B8. Sự cố thường gặp

| Hiện tượng | Cách xử lý |
|---|---|
| Lần mở đầu sau khi cập nhật hiện “Đang khởi động… Đừng đóng cửa sổ” vài phút | Bình thường: app đang sao lưu và nâng cấp database. Lần tách kho puzzle ra file riêng mất khoảng 5–10 phút và cần chừng 6 GB đĩa trống nếu đã nạp kho; các lần nâng cấp sau nhanh. Đóng cửa sổ lúc này sẽ huỷ nâng cấp và lần sau phải làm lại từ đầu |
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

Trình cài giữ lại file này khi cập nhật. Tắt kiểm tra cập nhật: thêm `[updates]` với `enabled = false`.

### B10. Cài và dùng trên macOS

Cần macOS 12 trở lên trên Mac Apple Silicon (M1 trở lên). Không cần cài thêm gì vì macOS có sẵn WebKit.

1. Tải `ChessCoach-macOS-<phiên bản>.dmg` ở trang Releases, mở file, kéo **ChessCoach** vào
   **Applications**. Phải chạy app từ `/Applications`: nếu mở thẳng trong dmg hoặc Downloads, macOS
   chạy app ở một đường dẫn tạm, làm cấu hình MCP trỏ sai.
2. Lần mở đầu, macOS báo không xác minh được nhà phát triển (app chưa notarize). Mở **System
   Settings → Privacy & Security**, kéo xuống, bấm **Open Anyway** rồi xác nhận. Cách khác bằng Terminal:
   `xattr -dr com.apple.quarantine /Applications/ChessCoach.app`.
3. Thiết lập như B3. Token Lichess lưu trong **Keychain**, nên macOS có thể hỏi quyền truy cập; chọn
   “Always Allow”.

Khác với Windows:

| | macOS |
|---|---|
| Thư mục dữ liệu | `~/Library/Application Support/ChessCoach` (database, `logs/app.log`, `runtime.json`) |
| Lệnh MCP cho Claude Desktop | `/Applications/ChessCoach.app/Contents/MacOS/chesscoach-mcp` (nút “Chép cấu hình MCP” điền sẵn) |
| File cấu hình Claude Desktop | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| Cập nhật | Banner báo bản mới kèm link: tải dmg, kéo đè vào Applications (dữ liệu giữ nguyên, database tự migration) |
| Gỡ cài đặt | Kéo `ChessCoach.app` vào Thùng rác; xoá `~/Library/Application Support/ChessCoach` nếu muốn bỏ dữ liệu; xoá mục “ChessCoach” trong Keychain Access |
| Tuỳ chỉnh (B9) | Chưa có chỗ tiện: `config.toml` phải nằm trong bundle. Sửa bundle làm hỏng chữ ký ad-hoc (khi đó chạy `codesign --force --deep -s - /Applications/ChessCoach.app`), và bản cập nhật kéo đè sẽ xoá file |
