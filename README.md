# ChessCoach

Huấn luyện viên cờ vua cá nhân chạy trên Windows. App đồng bộ ván của bạn từ Lichess và Chess.com, phân tích bằng Stockfish, so chỉ số kỹ năng với người chơi cùng dải Elo và gợi ý puzzle theo điểm yếu. AI coach (tuỳ chọn) chạy qua Claude Desktop.

*A personal chess coach for Windows: syncs your Lichess/Chess.com games, analyzes them with Stockfish, compares your skills with players at your target rating, and suggests puzzles for your weak spots. UI in Vietnamese and English.*

## Cài đặt

1. Tải `ChessCoach-Setup-<phiên bản>.exe` ở mục [Releases](https://github.com/WilliamDang257/chessy-coach/releases/latest).
2. Chạy file cài. Không cần quyền Admin. Windows có thể cảnh báo vì bản cài chưa ký số: bấm **More info → Run anyway**.
3. Mở ChessCoach → **Cài đặt** → nhập username Lichess và/hoặc Chess.com → đồng bộ.

Yêu cầu: Windows 10/11 64-bit, khuyến nghị RAM 8 GB, ổ trống ≥ 3 GB. Python và Stockfish đã có sẵn trong bản cài.

**Cập nhật:** app tự kiểm tra bản mới khi khởi động và cài đè khi bạn đồng ý. Ván cờ và cài đặt được giữ nguyên.

Hướng dẫn chi tiết (Claude Desktop, chuyển dữ liệu, sự cố): [docs/packaging-guide.md](docs/packaging-guide.md).

## Quyền riêng tư

- Ván cờ, ghi chú và cài đặt chỉ lưu trên máy bạn, trong `%LOCALAPPDATA%\ChessCoach`. App không có máy chủ riêng.
- Token Lichess (nếu nhập) nằm trong Windows Credential Manager, không lưu trong file.
- App chỉ kết nối tới: Lichess và Chess.com (tải ván, puzzle và tra kết quả tàn cuộc: chỉ gửi thế cờ), GitHub (kiểm tra bản cập nhật). Phân tích Stockfish chạy offline.
- Nếu dùng AI coach, nội dung chat đi qua Claude theo tài khoản của chính bạn.

## Giấy phép

Copyright (C) 2026 WilliamDang257

ChessCoach là phần mềm tự do, phát hành theo [GNU General Public License v3.0 or later](LICENSE). Chương trình được cung cấp **không kèm bất kỳ bảo hành nào**. Bảng giấy phép của các thành phần đi kèm (Stockfish, python-chess, dữ liệu Lichess…) nằm ở [LICENSES/README.md](LICENSES/README.md).

ChessCoach là dự án độc lập, không liên kết với và không được Lichess, Chess.com hay dự án Stockfish bảo trợ. Các tên này thuộc về chủ sở hữu tương ứng.

## Phát triển

Xem [docs/technical-design.md](docs/technical-design.md) (kiến trúc, chạy dev) và [docs/packaging-guide.md](docs/packaging-guide.md) (build bản phát hành).
