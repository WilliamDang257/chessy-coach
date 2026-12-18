-- 005_tools: giai đoạn 4 (kết nối Claude): log công cụ, game digest, ghi chú phiên.

CREATE TABLE tool_log (
  id          INTEGER PRIMARY KEY,
  ts          TEXT NOT NULL,
  tool        TEXT NOT NULL,
  caller      TEXT NOT NULL,              -- mcp / chat / app
  est_tokens  INTEGER NOT NULL,           -- ước tính token của kết quả (sau khi cắt)
  ms          INTEGER NOT NULL,
  error_code  TEXT,                       -- NULL = thành công
  truncated   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_tool_log_tool ON tool_log(tool, ts);

CREATE TABLE game_digests (
  game_id    INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
  version    INTEGER NOT NULL,            -- DIGEST_VERSION: đổi cách tính thì tạo lại
  digest     TEXT NOT NULL,               -- JSON, không gồm suggested_questions (tính lúc đọc theo ngôn ngữ)
  created_at TEXT NOT NULL
);

CREATE TABLE session_notes (
  id               INTEGER PRIMARY KEY,
  game_id          INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
  created_at       TEXT NOT NULL,
  summary          TEXT NOT NULL,
  lessons          TEXT NOT NULL,         -- JSON ["..."]
  review_plies     TEXT NOT NULL,         -- JSON [24, 31]
  asked_questions  TEXT NOT NULL,         -- JSON ["overview", "mistake:23"]
  mindset_updates  TEXT NOT NULL,         -- JSON [{ply, label, verdict}]
  source           TEXT NOT NULL          -- claude / chat
);
CREATE INDEX idx_session_notes_game ON session_notes(game_id);
