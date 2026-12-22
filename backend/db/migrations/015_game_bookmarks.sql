-- 015_game_bookmarks: người dùng đánh dấu ván để xem lại hoặc phân tích sâu sau, kèm ghi chú ngắn tùy chọn.
-- Bảng riêng (không thêm cột vào games): đồng bộ lại không chạm tới dấu; xóa ván thì xóa dấu theo.

CREATE TABLE game_bookmarks (
  game_id     INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
  note        TEXT NOT NULL DEFAULT '',
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);
CREATE INDEX idx_game_bookmarks_created ON game_bookmarks(created_at DESC);
