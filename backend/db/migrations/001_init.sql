-- 001_init: các bảng của giai đoạn 1 (nền tảng). Không sửa file này; thay đổi schema = thêm file mới.

CREATE TABLE games (
  id                 INTEGER PRIMARY KEY,
  platform           TEXT NOT NULL CHECK (platform IN ('chesscom','lichess','local')),
  platform_game_id   TEXT,
  source             TEXT NOT NULL CHECK (source IN ('sync','import')),
  fingerprint        TEXT,                   -- sha1 cho PGN không có ID
  pgn                TEXT NOT NULL,
  played_at          TEXT NOT NULL,
  time_class         TEXT NOT NULL,          -- ultrabullet/bullet/blitz/rapid/classical/daily
  color              TEXT NOT NULL CHECK (color IN ('white','black')),
  result             TEXT NOT NULL CHECK (result IN ('win','loss','draw')),
  termination        TEXT,                   -- checkmate/resign/timeout/agreement/...
  eco                TEXT,
  opening_name       TEXT,
  white_name         TEXT,
  black_name         TEXT,
  user_elo           INTEGER,
  opp_elo            INTEGER,
  platform_eval      TEXT,                   -- JSON, chỉ tham khảo
  counts_for_metrics INTEGER NOT NULL DEFAULT 1,
  left_theory_ply    INTEGER,
  analysis_status    TEXT NOT NULL DEFAULT 'pending'
                     CHECK (analysis_status IN ('pending','running','done','failed')),
  created_at         TEXT NOT NULL,
  UNIQUE (platform, platform_game_id)
);
CREATE UNIQUE INDEX idx_games_fp ON games(fingerprint) WHERE fingerprint IS NOT NULL;
CREATE INDEX idx_games_played ON games(played_at DESC);
CREATE INDEX idx_games_eco ON games(eco);

CREATE TABLE move_analysis (
  game_id        INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
  ply            INTEGER NOT NULL,           -- 1 = nước đầu tiên của Trắng
  is_user_move   INTEGER NOT NULL,
  phase          TEXT NOT NULL CHECK (phase IN ('opening','middlegame','endgame')),
  epd_before     TEXT NOT NULL,
  move_uci       TEXT NOT NULL,
  best_uci       TEXT NOT NULL,
  cp_best        INTEGER, mate_best INTEGER,      -- góc nhìn bên đi
  cp_second      INTEGER, mate_second INTEGER,
  cp_played      INTEGER, mate_played INTEGER,
  wp_best        REAL NOT NULL,                   -- 0..100
  wp_second      REAL,
  wp_played      REAL NOT NULL,
  wp_drop        REAL NOT NULL,
  class          TEXT NOT NULL CHECK (class IN ('best','good','inaccuracy','mistake','blunder')),
  missed_tactic  INTEGER NOT NULL DEFAULT 0,
  motifs         TEXT,                            -- JSON
  top_lines      TEXT,                            -- JSON [{cp, mate, pv_uci, pv_san}] cho nước sai
  clock_ms       INTEGER,
  engine_version TEXT NOT NULL,
  depth          INTEGER NOT NULL,
  PRIMARY KEY (game_id, ply)
);
CREATE INDEX idx_ma_epd ON move_analysis(epd_before);

CREATE TABLE mistakes (
  id                 INTEGER PRIMARY KEY,
  game_id            INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
  ply                INTEGER NOT NULL,
  phase              TEXT NOT NULL,
  eco                TEXT,
  motif              TEXT,
  kind               TEXT NOT NULL CHECK (kind IN ('inaccuracy','mistake','blunder','missed_tactic')),
  mindset            TEXT,
  mindset_confidence TEXT,
  mindset_feedback   TEXT,
  mindset_user_label TEXT,
  mindset_user_note  TEXT,
  comment            TEXT,                  -- JSON {template, params}: render theo ngôn ngữ ở UI
  UNIQUE (game_id, ply)
);
CREATE INDEX idx_mistakes_motif ON mistakes(motif);

CREATE TABLE jobs (
  id         INTEGER PRIMARY KEY,
  kind       TEXT NOT NULL,
  payload    TEXT NOT NULL,
  dedupe_key TEXT,
  priority   INTEGER NOT NULL DEFAULT 5,     -- số nhỏ chạy trước
  status     TEXT NOT NULL DEFAULT 'queued'
             CHECK (status IN ('queued','running','done','failed')),
  attempts   INTEGER NOT NULL DEFAULT 0,
  run_after  TEXT,
  last_error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX idx_jobs_queue ON jobs(status, priority, id);
CREATE UNIQUE INDEX idx_jobs_dedupe ON jobs(dedupe_key) WHERE status IN ('queued','running');

CREATE TABLE sync_state (
  platform        TEXT PRIMARY KEY CHECK (platform IN ('chesscom','lichess')),
  username        TEXT NOT NULL,
  last_end_time   TEXT,
  last_success_at TEXT,
  last_error      TEXT
);

CREATE TABLE sync_archive (                  -- chỉ Chess.com
  month      TEXT PRIMARY KEY,               -- YYYY-MM
  etag       TEXT,
  fetched_at TEXT NOT NULL
);

CREATE TABLE rating_history (
  platform   TEXT NOT NULL,
  time_class TEXT NOT NULL,
  date       TEXT NOT NULL,                  -- YYYY-MM-DD
  rating     INTEGER NOT NULL,
  PRIMARY KEY (platform, time_class, date)
);

CREATE TABLE current_view (
  id         INTEGER PRIMARY KEY CHECK (id = 1),
  kind       TEXT NOT NULL CHECK (kind IN ('game','puzzle','analysis')),
  ref_id     TEXT,
  ply        INTEGER,
  fen        TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE settings (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL                        -- JSON; token/API key nằm trong Credential Manager
);

CREATE TABLE opening_nodes (
  epd       TEXT NOT NULL,
  eco       TEXT NOT NULL,
  name      TEXT NOT NULL,
  variation TEXT,
  source    TEXT NOT NULL DEFAULT 'chess-openings',
  ply       INTEGER NOT NULL,                -- độ dài chuỗi nước tới thế cờ này
  PRIMARY KEY (epd, source)
) WITHOUT ROWID;
