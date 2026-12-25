# Đề xuất thay đổi kiến trúc

Ngày: 2026-12-19. Đã làm: P1, P2, P5 (trừ ký số). Các mục còn lại là **đề xuất**, chưa thực hiện. Các sửa lỗi nhỏ, tối ưu
đơn giản và giao diện đã làm trực tiếp, ghi trong changelog của `docs/technical-design.md`.

Mỗi mục: vấn đề quan sát được → đề xuất → lợi ích / chi phí / rủi ro. Thứ tự = mức ưu tiên đề nghị.

---

## P1. Tách kho puzzle ra file SQLite riêng

**Vấn đề.** Kho puzzle Lichess (~5.7 triệu dòng + bảng chủ đề) chiếm phần lớn `chesscoach.db`
(~1.5 GB). Hệ quả: mỗi lần có migration, app sao lưu nguyên 1.5 GB trước khi nâng cấp (chậm lần mở đầu,
tốn đĩa); WAL phình to khi nạp kho; chép dữ liệu sang máy mới nặng dù phần dữ liệu cá nhân chỉ vài chục MB.

**Đề xuất.** Đưa `puzzles`, `puzzle_theme` sang `puzzles.sqlite` cùng thư mục dữ liệu, `ATTACH` khi mở
kết nối. Dữ liệu người dùng (`puzzle_attempts`, rating) vẫn ở DB chính. Migration chỉ sao lưu DB chính.
Kho puzzle là dữ liệu tải lại được nên không cần sao lưu.

**Chi phí.** 1 migration chuyển dữ liệu (hoặc xoá và yêu cầu nạp lại), sửa `puzzles/store.py`,
`puzzles/bulk.py`, truy vấn có JOIN chéo. Rủi ro thấp; cần test chọn puzzle và nạp kho.

**Trạng thái (2026-12-25).** Đã làm: migration 017, `backend/db/store_migrations/`.

## P2. Truy cập DB ngoài vòng lặp sự kiện

**Vấn đề.** Backend dùng **một** kết nối SQLite chung, các handler đồng bộ chạy thẳng trên event loop.
Một truy vấn nặng (trang Cải thiện, Mục tiêu, thống kê) chặn mọi request khác, kể cả WebSocket phân tích
trực tiếp. Đã giảm bằng chỉ mục (migration 013), cache kỹ năng và chạy `/profile` trong thread với kết
nối riêng, nhưng các endpoint khác vẫn chạy trên loop.

**Đề xuất.** Một lớp `db.read(fn)` chạy `fn(conn)` trong thread pool với kết nối chỉ-đọc riêng mỗi luồng
(WAL cho phép đọc song song), và một hàng đợi ghi duy nhất. Chuyển dần các endpoint đọc nặng (`/improve`,
`/goals`, `/repertoire`, `/mindset/profile`, `/games` có bộ lọc) sang `db.read`.

**Chi phí.** Trung bình; phải rà các chỗ đọc-rồi-ghi trong cùng giao dịch. Lợi ích: giao diện không còn
“đứng” khi một tab tính toán lâu hoặc khi phân tích nền đang ghi.

**Trạng thái (2026-12-25).** Đã làm: `backend/db/access.py`. Lệnh ghi ngắn vẫn ở kết nối của vòng lặp sự kiện
(đã tuần tự sẵn), chỉ việc tính lâu rồi ghi mới qua luồng ghi.

## P3. Bảng cache chỉ số đã tính

**Vấn đề.** Chỉ số kỹ năng, xu hướng, hồ sơ được tính lại từ `move_analysis` theo yêu cầu. Cache trong bộ
nhớ (`goals/skills.py`) mất khi tắt app và chỉ phủ `user_skills`.

**Đề xuất.** Bảng `metrics_cache(key, params_hash, computed_at, json)` vô hiệu hoá theo sự kiện
`game_analyzed`/đổi cấu hình; dùng chung cho Hồ sơ, Cải thiện, Mục tiêu và công cụ MCP.

**Chi phí.** Thấp–trung bình. Cần quy tắc vô hiệu hoá rõ ràng để không hiện số cũ.

## P4. Bảng mức chuẩn: đảm bảo độ sâu đồng nhất

**Vấn đề.** Khi build tạm ngày 2026-12-19, 333 ván mẫu dừng trước độ sâu 16 vì giới hạn thời gian
(máy đang chạy song song nhiều việc). Chỉ số người dùng đo ở độ sâu 16 đầy đủ, nên so sánh bị lệch nhẹ
(phân tích nông hơn → ít lỗi bị phát hiện hơn). Tốc độ hiện ~5 phút/ván/worker: còn ~900 ván rapid
(ước tính ~70 giờ với 8 worker) chưa tính classical.

**Đề xuất.** (a) Bỏ giới hạn thời gian hoặc chuyển sang giới hạn theo số node khi phân tích ván mẫu;
ván chưa đạt độ sâu thì đánh dấu và loại khi build. (b) Giảm mục tiêu xuống 60 ván/dải cho bản 1 (đủ
cho bootstrap tứ phân vị), hoặc chạy builder trên máy riêng/đám mây. (c) Ghi `n_games` và tỉ lệ ván
nông vào `meta` để giao diện hiện “độ tin cậy” của mức chuẩn.

## P5. Trình cài đặt, ký số và cập nhật

**Vấn đề.** Bản phát hành là thư mục zip, chưa ký số (SmartScreen cảnh báo), cập nhật bằng giải nén đè;
đường dẫn `chesscoach-mcp.exe` trong cấu hình Claude Desktop vỡ nếu người dùng di chuyển thư mục.

**Đề xuất.** Installer Inno Setup (hoặc MSIX) cài vào `%LOCALAPPDATA%\Programs\ChessCoach`, tạo lối tắt,
tự ghi/cập nhật mục `chess-coach` trong `claude_desktop_config.json` (có hỏi trước), gỡ cài sạch.
Ký số bằng chứng thư code-signing. Kiểm tra phiên bản mới qua GitHub Releases.

**Chi phí.** Trung bình; chứng thư ký số tốn phí hằng năm.

**Trạng thái (2026-12-22).** Đã làm: installer Inno Setup (`packaging/installer.iss`), kiểm tra và cài
bản mới từ GitHub Releases trong app (`backend/core/updates.py`, `packaging/release.ps1`). Cài vào
Claude Desktop bằng gói `.mcpb` (2026-12-25). Không làm: ký số.

## P6. Khung tác vụ nền thống nhất

**Vấn đề.** Có 4 loại việc nền với 4 cách quản lý tiến độ khác nhau: hàng đợi phân tích ván, nạp kho
puzzle (file trạng thái riêng), suy ra repertoire, builder mức chuẩn (file JSON). Giao diện phải hỏi
từng API.

**Đề xuất.** Bảng `jobs(id, kind, state, progress_json, started_at, updated_at, error)` + một API
`/api/jobs` + một thanh trạng thái chung trên sidebar. Mỗi việc ghi checkpoint vào `jobs` để chạy tiếp
sau khi tắt app (đã làm riêng cho nạp puzzle).

## P7. Chia nhỏ gói giao diện

**Vấn đề.** Bundle JS một khối ~500 KB (react-chessboard, chess.js, i18n, mọi trang); cửa sổ đầu tiên
phải tải và parse hết.

**Đề xuất.** `React.lazy` theo trang (Hồ sơ, Puzzle, Cải thiện, Mục tiêu, Ôn tập, Cài đặt), giữ trang
Ván cờ trong gói chính. Thay đổi nhỏ về mã nhưng đụng tới định tuyến nên để duyệt cùng đợt.

## P8. Kiểm thử giao diện đầu-cuối

**Vấn đề.** Test frontend là unit test trên jsdom; tương tác bàn cờ (kéo/thả, bấm-để-đi, cuộn chuột),
bố cục cố định của trang ván và biểu đồ chưa được kiểm tra trong trình duyệt thật.

**Đề xuất.** Thêm Playwright với vài kịch bản (mở ván → thử lại nước → ghi chú; giải puzzle; trang Hồ
sơ) chạy trên bản build với DB mẫu nhỏ.

## P9. Ghi chú nước đi → phân tích lời văn bởi Claude

**Hiện trạng.** Nhận xét từ ghi chú dùng quy tắc cố định trên `intent`/`confidence` và phân loại Stockfish
(không dùng LLM trong app). Phần lời văn chỉ được Claude đọc khi người dùng hỏi (quy tắc T8).

**Đề xuất.** Công cụ MCP `analyze_move_notes` trả các ghi chú có lời văn + kết quả Stockfish theo nhóm,
để Claude tổng hợp “lối nghĩ” định kỳ (ví dụ trong bản tóm tắt tuần) và đề xuất bài tập. Đánh giá nước
vẫn hoàn toàn từ Stockfish. Cần cập nhật `coach-rules.md` (tăng `rules_version`).
