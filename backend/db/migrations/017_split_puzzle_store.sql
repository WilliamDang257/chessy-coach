-- 017_split_puzzle_store: kho puzzle chuyển sang puzzles.sqlite (db/store_migrations). Dữ liệu đã được chép sang
-- trước khi file này chạy (database._move_puzzles). Lịch sử giải và Elo puzzle ở lại; bỏ khóa ngoại tới puzzles vì
-- SQLite không cho khóa ngoại qua file khác.

CREATE TABLE puzzle_attempts_new (
  id           INTEGER PRIMARY KEY,
  puzzle_id    TEXT NOT NULL,              -- puzzles.id trong puzzles.sqlite
  attempted_at TEXT NOT NULL,
  solved       INTEGER NOT NULL,          -- 1: giải đúng cả lời giải; sai nước nào hoặc xem đáp án = 0
  seconds      REAL,
  revealed     INTEGER NOT NULL DEFAULT 0,
  source       TEXT NOT NULL DEFAULT 'app' -- app / review (thẻ ôn)
);
INSERT INTO puzzle_attempts_new SELECT id, puzzle_id, attempted_at, solved, seconds, revealed, source
  FROM puzzle_attempts;
DROP TABLE puzzle_attempts;
ALTER TABLE puzzle_attempts_new RENAME TO puzzle_attempts;
CREATE INDEX idx_attempts_puzzle ON puzzle_attempts(puzzle_id, attempted_at);

DROP TABLE main.puzzle_theme;
DROP TABLE main.puzzles;
DELETE FROM settings WHERE key = 'puzzle_store';
