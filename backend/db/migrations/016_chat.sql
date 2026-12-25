-- 016_chat: chat trong app (M12) bằng API key riêng của người dùng.

CREATE TABLE chat_messages (
  id          INTEGER PRIMARY KEY,
  session_id  TEXT NOT NULL,              -- một cuộc chat; mỗi ván có thể có nhiều cuộc
  game_id     INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
  role        TEXT NOT NULL,              -- user / assistant
  content     TEXT NOT NULL,
  tool_calls  TEXT NOT NULL DEFAULT '[]', -- JSON [{name, args, result}]: căn cứ của câu trả lời
  verified    INTEGER,                    -- câu trả lời: 1 = qua kiểm tra, 0 = "chưa kiểm chứng"; câu hỏi: NULL
  provider    TEXT,
  model       TEXT,
  ts          TEXT NOT NULL
);
CREATE INDEX idx_chat_messages_game ON chat_messages(game_id, id);
CREATE INDEX idx_chat_messages_session ON chat_messages(session_id, id);

CREATE TABLE llm_usage (
  id                  INTEGER PRIMARY KEY,
  ts                  TEXT NOT NULL,
  provider            TEXT NOT NULL,
  model               TEXT NOT NULL,
  input_tokens        INTEGER NOT NULL,   -- tổng đầu vào, gồm cả phần đọc và ghi cache
  cached_tokens       INTEGER NOT NULL,   -- phần đọc từ cache
  cache_write_tokens  INTEGER NOT NULL,
  output_tokens       INTEGER NOT NULL,   -- gồm cả token suy nghĩ
  cost_usd            REAL NOT NULL       -- ước tính theo bảng giá trong config lúc gọi
);
CREATE INDEX idx_llm_usage_ts ON llm_usage(ts);
