-- 007_puzzles: kho puzzle Lichess (nạp một lần, lọc khi dùng), lịch sử giải và Elo puzzle Glicko-2 theo nhóm chủ đề.

CREATE TABLE puzzles (
  id            TEXT PRIMARY KEY,         -- PuzzleId của Lichess
  fen           TEXT NOT NULL,            -- thế cờ trước nước đầu của đối phương
  moves         TEXT NOT NULL,            -- UCI cách nhau bởi dấu cách; nước đầu là của đối phương
  rating        INTEGER NOT NULL,
  rating_dev    INTEGER,
  popularity    INTEGER,
  nb_plays      INTEGER,
  themes        TEXT NOT NULL,            -- nhãn Lichess cách nhau bởi dấu cách (bảng nối puzzle_theme để lọc)
  opening_tags  TEXT
) WITHOUT ROWID;
CREATE INDEX idx_puzzles_rating ON puzzles(rating, popularity);

CREATE TABLE puzzle_theme (
  puzzle_id TEXT NOT NULL REFERENCES puzzles(id),
  theme     TEXT NOT NULL,
  PRIMARY KEY (theme, puzzle_id)
) WITHOUT ROWID;

CREATE TABLE puzzle_attempts (
  id           INTEGER PRIMARY KEY,
  puzzle_id    TEXT NOT NULL REFERENCES puzzles(id),
  attempted_at TEXT NOT NULL,
  solved       INTEGER NOT NULL,          -- 1: giải đúng cả lời giải; sai nước nào hoặc xem đáp án = 0
  seconds      REAL,
  revealed     INTEGER NOT NULL DEFAULT 0,
  source       TEXT NOT NULL DEFAULT 'app' -- app / review (thẻ ôn)
);
CREATE INDEX idx_attempts_puzzle ON puzzle_attempts(puzzle_id, attempted_at);

CREATE TABLE theme_ratings (             -- Glicko-2 theo nhóm chủ đề
  theme_group TEXT PRIMARY KEY,          -- 'overall', 'fork', 'pin', 'endgame_rook'...
  rating      REAL NOT NULL,
  rd          REAL NOT NULL,
  volatility  REAL NOT NULL,
  attempts    INTEGER NOT NULL DEFAULT 0,
  updated_at  TEXT NOT NULL
);
