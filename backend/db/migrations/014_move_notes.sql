-- 014_move_notes: ghi chú của người dùng cho một nước của mình (mục đích, mức tự tin, suy nghĩ lúc đi).
-- Tổng hợp cùng move_analysis để chỉ ra lối chơi và ý định hay dẫn tới sai lầm (backend/profile/move_notes.py).

CREATE TABLE move_notes (
  id          INTEGER PRIMARY KEY,
  game_id     INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
  ply         INTEGER NOT NULL,
  intent      TEXT CHECK (intent IN ('attack','defense','tactic','plan','development','prophylaxis',
                                     'trade','time_pressure','other')),
  confidence  TEXT CHECK (confidence IN ('sure','unsure','guess')),
  text        TEXT NOT NULL DEFAULT '',
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL,
  UNIQUE (game_id, ply)
);
