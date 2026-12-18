-- 006_explorer_cache: cache Lichess Opening Explorer theo thế cờ và tham số (lookup_knowledge, phần stats).

CREATE TABLE explorer_cache (
  key        TEXT PRIMARY KEY,            -- "<db>|<fen>|<ratings>|<speeds>"
  body       TEXT NOT NULL,               -- JSON đã rút gọn
  fetched_at TEXT NOT NULL
);
