-- 018_study: trang Study (lý thuyết khai cuộc, tàn cuộc tốt, tàn cuộc xe) và cache Lichess Tablebase.
-- Nội dung bài học nằm ở assets/study (không vào DB); ở đây chỉ có tiến độ và lịch ôn của người dùng.

CREATE TABLE study_attempts (
  id           INTEGER PRIMARY KEY,
  exercise_id  TEXT NOT NULL,             -- "<lesson_id>.<tên bài>"
  lesson_id    TEXT NOT NULL,
  score        REAL NOT NULL CHECK (score IN (0, 0.5, 1)),  -- 1 đúng ngay, 0.5 thử lại/xem gợi ý, 0 sai
  source       TEXT NOT NULL CHECK (source IN ('lesson','review')),
  seconds      REAL,
  detail       TEXT,                      -- JSON ngắn: câu trả lời, lý do sai
  attempted_at TEXT NOT NULL
);
CREATE INDEX idx_study_attempts_exercise ON study_attempts(exercise_id, id);
CREATE INDEX idx_study_attempts_at ON study_attempts(attempted_at);

CREATE TABLE study_lessons (
  lesson_id       TEXT PRIMARY KEY,
  started_at      TEXT,
  completed_at    TEXT,                   -- lần đầu làm đủ mọi bài tập; "đã vững" suy ra từ study_attempts
  dismissed_until TEXT                    -- ẩn khỏi gợi ý tới lúc này
);

-- Lịch ôn FSRS riêng: review_cards bắt buộc có FEN và CHECK(kind), câu trắc nghiệm không khớp.
CREATE TABLE study_cards (
  id          INTEGER PRIMARY KEY,
  exercise_id TEXT NOT NULL UNIQUE,
  lesson_id   TEXT NOT NULL,
  due         TEXT NOT NULL,
  state       INTEGER NOT NULL DEFAULT 1, -- FSRS: 1 learning, 2 review, 3 relearning
  step        INTEGER,
  stability   REAL,
  difficulty  REAL,
  last_review TEXT,
  reps        INTEGER NOT NULL DEFAULT 0,
  lapses      INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_study_cards_due ON study_cards(due);

CREATE TABLE tablebase_cache (
  fen        TEXT PRIMARY KEY,            -- FEN chuẩn hóa, đồng hồ 50 nước = 0
  body       TEXT NOT NULL,               -- JSON đã rút gọn
  fetched_at TEXT NOT NULL
);
