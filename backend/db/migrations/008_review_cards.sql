-- 008_review_cards: thẻ ôn FSRS (thế cờ từng sai, puzzle giải sai, biến khai cuộc) và nhật ký ôn.

CREATE TABLE review_cards (
  id            INTEGER PRIMARY KEY,
  fen           TEXT NOT NULL,            -- thế cờ người ôn phải đi (FEN đầy đủ)
  answer_moves  TEXT NOT NULL,            -- JSON UCI: nước đúng (mistake/opening) hoặc cả lời giải (puzzle)
  kind          TEXT NOT NULL CHECK (kind IN ('mistake','opening','puzzle')),
  source        TEXT NOT NULL,            -- app / claude / coach
  mistake_id    INTEGER REFERENCES mistakes(id) ON DELETE SET NULL,
  game_id       INTEGER REFERENCES games(id) ON DELETE CASCADE,
  ply           INTEGER,                  -- nước của ván mà thẻ hỏi lại (giữ khi phân tích lại ván)
  repertoire_id INTEGER,                  -- bảng repertoire có ở giai đoạn 5.3
  puzzle_id     TEXT,
  due           TEXT NOT NULL,
  state         INTEGER NOT NULL DEFAULT 1,   -- FSRS: 1 learning, 2 review, 3 relearning
  step          INTEGER,
  stability     REAL,
  difficulty    REAL,
  last_review   TEXT,
  reps          INTEGER NOT NULL DEFAULT 0,
  lapses        INTEGER NOT NULL DEFAULT 0,
  suspended     INTEGER NOT NULL DEFAULT 0,
  created_at    TEXT NOT NULL
);
CREATE INDEX idx_cards_due ON review_cards(suspended, due);
CREATE UNIQUE INDEX idx_cards_game_ply ON review_cards(game_id, ply) WHERE game_id IS NOT NULL;
CREATE UNIQUE INDEX idx_cards_puzzle ON review_cards(puzzle_id) WHERE puzzle_id IS NOT NULL;

CREATE TABLE card_reviews (
  id          INTEGER PRIMARY KEY,
  card_id     INTEGER NOT NULL REFERENCES review_cards(id) ON DELETE CASCADE,
  reviewed_at TEXT NOT NULL,
  rating      INTEGER NOT NULL,           -- FSRS: 1 again, 2 hard, 3 good, 4 easy
  correct     INTEGER NOT NULL,
  seconds     REAL
);
CREATE INDEX idx_card_reviews_card ON card_reviews(card_id, reviewed_at);
