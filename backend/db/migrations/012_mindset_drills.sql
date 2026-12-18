-- 012_mindset_drills: kết quả chế độ luyện tư duy (từng bước của một lượt ôn thẻ sai lầm).
-- Bằng chứng trực tiếp về cách người dùng suy nghĩ, có trọng số cao hơn nhãn suy ra từ ván (mindset.drill_weight).

CREATE TABLE mindset_drills (
  id            INTEGER PRIMARY KEY,
  card_id       INTEGER REFERENCES review_cards(id) ON DELETE SET NULL,
  game_id       INTEGER REFERENCES games(id) ON DELETE CASCADE,
  ply           INTEGER,
  drilled_at    TEXT NOT NULL,
  threat_ok     INTEGER,                  -- bước 1 thấy đe dọa; NULL: không chấm được
  candidates_ok INTEGER,                  -- bước 2 có nước tốt trong các nước ứng viên
  move_ok       INTEGER NOT NULL,         -- bước 3 nước chọn
  safety_ok     INTEGER,                  -- bước 4 kiểm tra an toàn; NULL: không có dữ liệu để chấm
  answers       TEXT NOT NULL             -- JSON câu trả lời (UCI)
);
CREATE INDEX idx_drills_at ON mindset_drills(drilled_at);
