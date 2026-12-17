-- 004_goals: ảnh chụp chỉ số kỹ năng và mục tiêu (M11 phần 1).
-- skill_snapshots tách theo time_class: cửa sổ chỉ số là 30 ván gần nhất cùng thể thức.

CREATE TABLE skill_snapshots (
  taken_at     TEXT NOT NULL,
  platform     TEXT NOT NULL,            -- chesscom / lichess / all
  time_class   TEXT NOT NULL,            -- blitz / rapid / classical
  metric       TEXT NOT NULL,
  phase        TEXT NOT NULL DEFAULT 'all',
  value        REAL NOT NULL,
  low          REAL,                     -- khoảng tin cậy 80% (bootstrap theo ván)
  high         REAL,
  sample_games INTEGER NOT NULL,
  PRIMARY KEY (taken_at, platform, time_class, metric, phase)
);
CREATE INDEX idx_snapshots_lookup ON skill_snapshots(platform, time_class, taken_at);

CREATE TABLE goals (
  id               INTEGER PRIMARY KEY,
  target_elo       INTEGER NOT NULL,
  platform         TEXT NOT NULL CHECK (platform IN ('chesscom','lichess')),
  time_class       TEXT NOT NULL,
  deadline         TEXT NOT NULL,
  minutes_per_week INTEGER NOT NULL,
  baseline_at      TEXT NOT NULL,        -- taken_at của ảnh chụp skill_snapshots lúc đặt mục tiêu
  status           TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','achieved','abandoned')),
  created_via      TEXT NOT NULL,        -- app / claude
  created_at       TEXT NOT NULL
);
