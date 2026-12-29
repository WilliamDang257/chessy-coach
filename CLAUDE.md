# CLAUDE.md
## Nguồn sự thật
- docs/Chess_coach_app_description.md, docs/technical-design.md, docs/coach-rules.md. Đọc trước khi sửa.
- Phiên bản 1 = giai đoạn 1-5 trong docs/Chess_coach_app_description.md (mục Lộ trình).
- Mâu thuẫn: schema/chỉ số/API theo technical-design.md; phạm vi/lộ trình theo Chess_coach_app_description.md; hành vi AI coach theo coach-rules.md.
## Quy ước
- Python 3.15, FastAPI, ruff + mypy; React + TypeScript, ESLint.
- Không tính nước đi bằng LLM; mọi đánh giá từ Stockfish, hoặc từ tablebase khi thế cờ ≤ 7 quân.
- Ngưỡng phân loại nước và độ sâu đo chỉ số đọc từ config, không hard-code.
- Chuỗi giao diện qua i18n (vi, en); thuật ngữ cờ giữ tiếng Anh.
- Không ghi API key, token, nội dung sách vào log.
- Đổi schema = thêm file migration mới, không sửa file cũ.
## Lệnh
- Test: pytest; frontend: npm test
- Chạy dev: xem docs/technical-design.md, mục Cấu trúc thư mục