-- 019_study_drills: kết quả các lượt luyện nhanh của Study (trắc nghiệm tổng hợp, tìm tọa độ).
-- Không tính vào điểm bài học: đây là luyện tập ngẫu nhiên, không gắn với một bài cụ thể.

CREATE TABLE study_drills (
  id        INTEGER PRIMARY KEY,
  kind      TEXT NOT NULL CHECK (kind IN ('quiz','coords')),
  variant   TEXT NOT NULL,                -- quiz: "all" hoặc các chủ đề; coords: "<giây>-<bên>"
  correct   INTEGER NOT NULL CHECK (correct >= 0),
  total     INTEGER NOT NULL CHECK (total >= correct),
  seconds   REAL NOT NULL CHECK (seconds >= 0),
  played_at TEXT NOT NULL
);
CREATE INDEX idx_study_drills_kind ON study_drills(kind, variant, id);
