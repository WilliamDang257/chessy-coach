-- Kho puzzle Lichess (file puzzles.sqlite, tách khỏi DB chính): dữ liệu tải lại được, không cần sao lưu.
-- Bảng và chỉ mục giữ đúng như migration 007 + 011 của DB chính để bước chuyển kho cũ chép được nguyên trang.

CREATE TABLE puzzles (
  id            TEXT PRIMARY KEY,         -- PuzzleId của Lichess
  fen           TEXT NOT NULL,            -- thế cờ trước nước đầu của đối phương
  moves         TEXT NOT NULL,            -- UCI cách nhau bởi dấu cách; nước đầu là của đối phương
  rating        INTEGER NOT NULL,
  rating_dev    INTEGER,
  popularity    INTEGER,
  nb_plays      INTEGER,
  themes        TEXT NOT NULL,
  opening_tags  TEXT
) WITHOUT ROWID;
CREATE INDEX idx_puzzles_pick ON puzzles(rating, popularity, nb_plays);

CREATE TABLE puzzle_theme (
  theme      TEXT NOT NULL,
  rating     INTEGER NOT NULL,
  popularity INTEGER NOT NULL,             -- COALESCE(puzzles.popularity, 0)
  nb_plays   INTEGER NOT NULL,             -- COALESCE(puzzles.nb_plays, 0)
  puzzle_id  TEXT NOT NULL,
  PRIMARY KEY (theme, rating, popularity, nb_plays, puzzle_id)
) WITHOUT ROWID;
CREATE INDEX idx_puzzle_theme_id ON puzzle_theme(puzzle_id);

CREATE TABLE store_state (                 -- một dòng khi kho đã nạp xong
  id          INTEGER PRIMARY KEY CHECK (id = 1),
  count       INTEGER NOT NULL,
  imported_at TEXT NOT NULL,
  source      TEXT NOT NULL
);
