-- 011_puzzle_pick_index: chọn puzzle nhanh trên kho đầy đủ (~6 triệu bài).
-- puzzles là bảng WITHOUT ROWID khóa theo id dạng chữ: lọc nb_plays phải tra từng dòng (đọc ngẫu nhiên khắp
-- file). Chỉ mục phủ (rating, popularity, nb_plays) và bảng nối chủ đề mang sẵn các cột lọc cho phép lọc và
-- xếp hạng chỉ trên chỉ mục; chỉ ``count × candidate_factor`` bài cuối cùng mới đọc dòng đầy đủ.

DROP INDEX idx_puzzles_rating;
CREATE INDEX idx_puzzles_pick ON puzzles(rating, popularity, nb_plays);

CREATE TABLE puzzle_theme_new (
  theme      TEXT NOT NULL,
  rating     INTEGER NOT NULL,
  popularity INTEGER NOT NULL,             -- COALESCE(puzzles.popularity, 0)
  nb_plays   INTEGER NOT NULL,             -- COALESCE(puzzles.nb_plays, 0)
  puzzle_id  TEXT NOT NULL,
  PRIMARY KEY (theme, rating, popularity, nb_plays, puzzle_id)
) WITHOUT ROWID;
INSERT INTO puzzle_theme_new (theme, rating, popularity, nb_plays, puzzle_id)
  SELECT t.theme, p.rating, COALESCE(p.popularity, 0), COALESCE(p.nb_plays, 0), p.id
  FROM puzzle_theme t JOIN puzzles p ON p.id = t.puzzle_id;
DROP TABLE puzzle_theme;
ALTER TABLE puzzle_theme_new RENAME TO puzzle_theme;
CREATE INDEX idx_puzzle_theme_id ON puzzle_theme(puzzle_id);
