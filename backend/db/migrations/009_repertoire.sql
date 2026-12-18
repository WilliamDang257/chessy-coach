-- 009_repertoire: repertoire suy ra từ ván (nước người dùng hay đi ở các thế cờ đầu ván) và thẻ ôn khai cuộc.

CREATE TABLE repertoire (
  id          INTEGER PRIMARY KEY,
  color       TEXT NOT NULL CHECK (color IN ('white','black')),
  epd         TEXT NOT NULL,             -- thế cờ người dùng phải đi
  ply         INTEGER NOT NULL,          -- ply của nước (1 = nước đầu của Trắng), lần gặp sớm nhất
  move_uci    TEXT NOT NULL,             -- nước người dùng hay đi
  times       INTEGER NOT NULL,
  share       REAL NOT NULL,             -- tỷ lệ chọn nước này tại thế đó
  score       REAL,                      -- điểm trung bình của người dùng (thắng 1, hòa 0.5)
  engine_ok   INTEGER,                   -- 0 nếu wp_drop trung vị vượt ngưỡng inaccuracy; NULL: chưa phân tích
  wp_drop     REAL,                      -- trung vị mức giảm xác suất thắng của nước này (ván đã phân tích)
  best_uci    TEXT,                      -- nước tốt nhất theo engine khi nước quen dùng yếu
  origin      TEXT NOT NULL DEFAULT 'inferred' CHECK (origin IN ('inferred','user')),
  user_status TEXT CHECK (user_status IN ('pinned','removed')),  -- job không ghi đè dòng có user_status
  updated_at  TEXT NOT NULL,
  UNIQUE (color, epd)
);

CREATE UNIQUE INDEX idx_cards_repertoire ON review_cards(repertoire_id) WHERE repertoire_id IS NOT NULL;
