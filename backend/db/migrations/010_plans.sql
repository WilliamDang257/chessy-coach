-- 010_plans: trọng tâm tuần của mục tiêu (bộ chọn quy tắc, save_plan của Claude, sửa trong app).

CREATE TABLE plans (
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
  done_count       INTEGER NOT NULL DEFAULT 0,  -- cập nhật khi đọc kế hoạch
  UNIQUE (plan_id, rank)
);
