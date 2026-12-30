// Kiểu dữ liệu theo hợp đồng API của backend (docs/technical-design.md, "Hợp đồng API").
// Điểm trong REST tính từ góc nhìn người dùng; WebSocket phân tích dùng góc nhìn Trắng.

import type { ThemePref } from '../lib/theme'

export type Platform = 'chesscom' | 'lichess' | 'local'
export type Color = 'white' | 'black'
export type MoveClass = 'best' | 'good' | 'inaccuracy' | 'mistake' | 'blunder'
export type MistakeKind = 'inaccuracy' | 'mistake' | 'blunder' | 'missed_tactic'
export type Phase = 'opening' | 'middlegame' | 'endgame'

export interface Score {
  cp: number | null
  mate: number | null
}

export interface GameSummary {
  id: number
  platform: Platform
  platform_game_id: string | null
  source: 'sync' | 'import'
  played_at: string
  time_class: string
  color: Color
  result: 'win' | 'loss' | 'draw'
  termination: string | null
  eco: string | null
  opening_name: string | null
  white_name: string | null
  black_name: string | null
  user_elo: number | null
  opp_elo: number | null
  counts_for_metrics: boolean
  left_theory_ply: number | null
  // 'none': chưa phân tích và chưa xếp hàng (ván đồng bộ cũ ngoài N ván gần nhất); mở ván sẽ xếp phân tích
  analysis_status: 'none' | 'pending' | 'running' | 'done' | 'failed'
  /** Đang chờ với ưu tiên của người dùng (bấm “Ưu tiên” hoặc mở ván): chạy trước ván tự động. */
  analysis_prioritized?: boolean
  // Chỉ khi đang phân tích trong app: positions = thế cờ ở độ sâu đo, mistakes = phân tích thêm nước sai
  analysis_progress?: AnalysisProgress | null
  /** Dấu “xem lại sau” của người dùng; null khi chưa đánh dấu. */
  bookmark?: GameBookmark | null
}

export interface GameBookmark {
  note: string
  created_at: string
  updated_at: string
}

export interface AnalysisProgress {
  stage: 'positions' | 'mistakes'
  done: number
  total: number
}

export interface GameListItem extends GameSummary {
  mistake_counts: Partial<Record<MistakeKind, number>>
}

export interface GameList {
  total: number
  /** Số ván bị ẩn bởi bộ lọc thể thức (vẫn ở DB). */
  hidden: number
  /** Thắng/hòa/thua của mọi ván khớp bộ lọc. */
  results: { win: number; draw: number; loss: number }
  items: GameListItem[]
}

export interface MoveInfo {
  ply: number
  uci: string
  san: string
  fen: string
}

export interface TopLine extends Score {
  pv_uci: string[]
  pv_san: string[]
}

export interface MoveAnalysis {
  ply: number
  is_user_move: boolean
  phase: Phase
  class: MoveClass
  missed_tactic: boolean
  wp_drop: number
  best_uci: string
  best_san: string
  eval_after: Score
  eval_best: Score
  top_lines: TopLine[]
  clock_ms: number | null
  engine_version: string
  depth: number
}

export interface CommentTemplate {
  template: string
  params: Record<string, string | number>
}

export type MindsetLabel =
  | 'no_blunder_check'
  | 'no_cct'
  | 'rushed'
  | 'greedy'
  | 'no_plan'
  | 'let_go'
  | 'time_panic'
  | 'miscalculation'

export interface Mistake {
  id: number
  ply: number
  kind: MistakeKind
  phase: Phase
  motif: string | null
  mindset: MindsetLabel | null
  mindset_confidence: 'high' | 'medium' | null
  mindset_feedback?: 'confirm' | 'reject' | 'relabel' | null
  mindset_user_label?: MindsetLabel | null
  mindset_user_note?: string | null
  comment: CommentTemplate
}

export interface GameDetail extends GameSummary {
  headers: Record<string, string>
  start_fen: string
  moves: MoveInfo[]
  analysis: MoveAnalysis[]
  mistakes: Mistake[]
}

export interface ImportResult {
  added: number[]
  duplicates: number[]
  errors: { index: number; code: string; message: string }[]
}

export interface UiPrefs {
  sidebar_collapsed: boolean
  /** Cỡ bàn cờ trang ván so với cỡ lớn nhất vừa màn hình (0,5–1). */
  board_scale: number
}

export interface Settings {
  language: 'vi' | 'en'
  theme: ThemePref
  chesscom_username: string | null
  lichess_username: string | null
  has_lichess_token: boolean
  classification: { inaccuracy: number; mistake: number; blunder: number }
  coach_prefs: CoachPrefs
  ui_prefs: UiPrefs
}

export interface SettingsUpdate {
  language?: 'vi' | 'en'
  theme?: ThemePref
  chesscom_username?: string
  lichess_username?: string
  lichess_token?: string
  coach_prefs?: Partial<CoachPrefs>
  ui_prefs?: Partial<UiPrefs>
}

export interface SyncStatus {
  platforms: {
    platform: 'chesscom' | 'lichess'
    username: string
    last_end_time: string | null
    last_success_at: string | null
    last_error: string | null
  }[]
  jobs: Record<string, Record<string, number>>
  games_pending_analysis: number
  /** Đồng bộ đang chạy: Chess.com đếm theo tháng (total biết trước), Lichess đếm theo ván (total null). */
  progress: { platform: 'chesscom' | 'lichess'; done: number; total: number | null; added: number }[]
}

// M11: mục tiêu và gap analysis (docs/technical-design.md, POST /goals, GET /goals/{id}/gap)
export type GoalPlatform = 'chesscom' | 'lichess'
export type GoalTimeClass = 'blitz' | 'rapid' | 'classical'
export interface GoalInput {
  target_elo: number
  platform: GoalPlatform
  time_class: GoalTimeClass
  deadline: string
  minutes_per_week: number
}
export interface Goal extends GoalInput {
  goal_id: number
  baseline_at: string
  status: 'active' | 'achieved' | 'abandoned'
  created_at: string
  current_elo: number | null
  target_lichess_elo: number
  target_band: string
}
export interface GapMetric {
  metric: string
  phase: 'all' | Phase
  value: number
  low: number | null
  high: number | null
  sample_games: number
  dir: 1 | -1
  band_median?: number
  band_p25?: number | null
  band_p75?: number | null
  band_games?: number
  gap?: number
  priority?: number | null
  insufficient_samples?: { have: number; need: number }
}
export interface InsufficientData {
  reason: 'few_games' | 'no_benchmark_for_time_class' | 'missing' | 'benchmark_mismatch'
  [key: string]: unknown
}
export interface GapAnalysis {
  goal_id: number
  band: string
  target_elo: number
  target_lichess_elo: number
  sample_games: number
  window: { from: string | null; to: string | null }
  metrics: GapMetric[]
  top_weaknesses: { metric: string; phase: 'all' | Phase; priority: number; focus_topics: string[] }[]
  insufficient_data?: InsufficientData[]
}

// GET /api/tips/params — ngưỡng đang dùng, để trang Mẹo & thuật ngữ hiện số thật
export type TipsParams = Record<string, number>

export interface Health {
  status: string
  version: string
  schema_version: number
  openings: number
  engine: { available: boolean; version: string | null; error: string | null }
}

export interface UpdateInfo {
  current: string
  latest: string | null
  available: boolean
  page_url: string | null
  notes: string | null
  asset_name: string | null
  error: string | null
  can_install: boolean
  repo_url: string
}

export interface UpdateStatus {
  downloaded: number
  total: number | null
  last_update: { version: string; ok: boolean } | null
}

export type ExplainDepth = 'short' | 'medium' | 'deep'
export type PieceRef = { piece: string; square: string }
export type Fact = { type: string; [key: string]: unknown }
export interface ExplainLine {
  san: string[]
  motifs?: string[]
  wp?: number
}
export interface PlanItem {
  piece?: string
  target?: string
  capture?: boolean
  idea?: string
  files?: string[]
  squares?: string[]
}
// GET /api/games/{id}/explain — cùng định dạng với công cụ explain_move (backend/tools/explain_tool.py)
export interface Explanation {
  game_id: number
  ply: number
  analyzed: boolean
  move: { uci: string; san: string; number: string }
  by: 'user' | 'opponent'
  phase: Phase
  class?: MoveClass
  wp_before?: number
  wp_after?: number
  opening?: { eco: string; name: string }
  motifs?: string[]
  best_lines?: ExplainLine[]
  layers: {
    direct?: Fact[]
    tactical?: { refutation?: ExplainLine; missed?: ExplainLine; proof?: ExplainLine }
    positional?: { deltas: Fact[] }
    plan?: PlanItem[]
    principle?: { id: string; puzzle_themes?: string[] }[]
    comparison?: { best_direct: Fact[]; best_positional: Fact[] }
  }
  mindset?: { label?: string; confidence?: string; phrasing?: string; question?: string; habit?: string; for?: string }
  training?: { retry_ply?: number; puzzle_themes: string[] }
  source?: { engine: string; depth: number; lines_depth?: number }
  /** Ghi chú nước đi của người dùng (quy tắc T8). */
  user_note?: { intent?: string; confidence?: string; text?: string }
  presentation: { template: string; sections: number[]; variant: 'mistake' | 'missed_tactic' | 'good' | 'opponent' | 'theory'; depth: ExplainDepth }
}

// WebSocket /api/analysis/stream
export interface LiveLine {
  rank: number
  cp: number | null // góc nhìn Trắng
  mate: number | null
  pv_uci: string[]
  pv_san: string[]
}

export type LiveMessage =
  | { type: 'lines'; fen: string; depth: number; lines: LiveLine[] }
  | { type: 'game_over'; fen: string; result: string; reason: string }
  | { type: 'error'; code: string; message: string }

// Phiên hỏi đáp với Claude (M3)
export interface SuggestedQuestion {
  id: string
  ply: number | null
  text: string
}
export interface GameDigest {
  game_id: number
  analysis_status: string
  suggested_questions: SuggestedQuestion[]
}
// GET /api/games/{id}/chat-pack — gói dữ liệu để chép vào chat AI bất kỳ (backend/coach/chat_pack.py)
export interface ChatPackTurningPoint {
  ply: number
  number: string
  by: 'user' | 'opponent'
  san: string
  best_san: string
  phase: Phase
  class: MoveClass
  wp_drop: number
  motif?: string
}
export interface ChatPackGame {
  game_id: number
  platform: Platform
  played_at: string
  result: 'win' | 'loss' | 'draw'
  termination: string | null
  color: Color
  time_class: string
  time_control: string | null
  players: { user: { name: string | null; elo: number | null }; opponent: { name: string | null; elo: number | null } }
  opening: { eco: string | null; name: string | null; left_theory_at_ply: number | null }
  plies: number
  analysis_status: string
  turning_points?: ChatPackTurningPoint[]
  eval_curve?: [number, number][]
  user_wp_loss_by_phase?: Record<Phase, number>
  weakest_phase?: Phase | null
  user_best_position?: { ply: number; number: string; user_win_pct: number }
}
export interface ChatPackMove extends Explanation {
  fen_before: string
  clock_ms?: number
}
export interface ChatPack {
  scope: 'game' | 'move'
  game_id: number
  language: 'vi' | 'en'
  depth: ExplainDepth
  instructions: string
  game: ChatPackGame
  pgn: string
  moves: ChatPackMove[]
  suggested_questions?: SuggestedQuestion[]
}
export interface SessionNote {
  id: number
  created_at: string
  summary: string
  lessons: string[]
  review_plies: number[]
  source: string
}
export interface McpLaunch {
  command: string
  args?: string[]
  env?: Record<string, string>
}
export interface CoachRules {
  rules_version: number
  language: string
  project_instructions: string
  mcp_server: McpLaunch
}

// Puzzle (M6, M9)
export interface Puzzle {
  id: string
  fen: string
  start_fen: string
  opponent_move: { uci: string; san: string }
  solution: string[]
  solution_san: string[]
  to_move: 'white' | 'black'
  rating: number
  popularity: number | null
  nb_plays: number | null
  themes: string[]
  opening_tags: string[]
}
export interface PuzzleSet {
  rating_range: [number, number]
  rating_group: string
  available: number
  puzzles: Puzzle[]
}
export interface PuzzleStoreStatus {
  count: number
  imported_at: string | null
  importing: {
    stage: 'download' | 'import' | 'sort' | 'merge'
    bytes: number
    total_bytes: number | null
    puzzles: number
    merged: number
    merge_total: number | null
  } | null
  /** Có lần nạp dở dang (app tắt giữa chừng) chưa chạy tiếp. */
  paused?: boolean
  error: string | null
}
export interface ThemeRating {
  group: string
  rating: number
  rd: number
  attempts: number
  updated_at: string
}
export interface AttemptResult {
  puzzle_id: string
  solved: boolean
  ratings: { group: string; before: number; after: number }[]
}

// Thẻ ôn FSRS (M9)
export interface ReviewCard {
  id: number
  kind: 'mistake' | 'opening' | 'puzzle'
  source: string
  fen: string
  answer: string[]
  answer_san: string[]
  to_move: 'white' | 'black'
  due: string
  reps: number
  lapses: number
  game?: {
    game_id: number
    ply: number
    played_san: string
    mistake_kind: string | null
    motif: string | null
    mindset: string | null
    white: string | null
    black: string | null
    played_at: string
  }
  puzzle?: { id: string; rating: number; themes: string[] }
}
export interface DueCards {
  due_count: number
  new_waiting: number
  total: number
  next_due: string | null
  cards: ReviewCard[]
}
export interface CardAnswer {
  card_id: number
  rating: 'again' | 'hard' | 'good' | 'easy'
  due: string
  state: string
  ratings?: { group: string; before: number; after: number }[]
}

// Trọng tâm tuần (backend/goals/plan.py)
export interface PlanBudget {
  minutes_per_week: number
  review_cards_due: number
  review_minutes: number
  puzzle_minutes: number
  minutes_per_puzzle: number
  max_puzzles: number
}
export interface PlanFocus {
  rank: number
  metric: string
  phase: 'all' | Phase
  puzzle_themes: string[]
  suggested_count: number
  done_count: number
  rating_group: string
  puzzle_rating: number
}
export interface WeeklyPlan {
  plan_id: number
  goal_id: number
  week_start: string
  author: 'rules' | 'claude' | 'app' | string
  note: string | null
  updated_at: string
  budget: PlanBudget
  focus: PlanFocus[]
}
export interface PlanFocusInput {
  metric: string
  phase: 'all' | Phase
  puzzle_themes: string[]
  suggested_count: number
}
export interface WeaknessExample {
  game_id: number
  ply: number
  kind: string
  motif: string | null
  phase: Phase
  played_at: string
  opponent: string | null
}
export interface Weakness {
  metric: string
  phase: 'all' | Phase
  priority: number | null
  focus_topics: string[]
  puzzle_themes: string[]
  examples: WeaknessExample[]
  value?: number
  band_median?: number
  count?: number
  sample_games?: number
}

// GET /api/repertoire
export interface RepertoireNode {
  id: number
  color: 'white' | 'black'
  fen: string
  ply: number
  move_uci: string
  move_san: string
  times: number
  share: number
  score: number | null
  engine_ok: boolean | null
  wp_drop: number | null
  best_uci: string | null
  best_san: string | null
  user_status: 'pinned' | 'removed' | null
}
/** Nước quen dùng bị engine đánh giá yếu, kèm đường đi tới thế cờ và ván ví dụ. */
export interface WeakRepertoireNode extends RepertoireNode {
  line: string[]
  opening: string | null
  examples: { game_id: number; ply: number; played_at: string; result: string; opponent: string | null }[]
}
export interface RepertoireSummary {
  white: number
  black: number
  ok: number
  weak: number
  unchecked: number
  min_times: number
  min_share: number
  max_move: number
}

// GET /api/improve
export interface ImproveData {
  goal: Goal | null
  weaknesses: { source: 'gap' | 'mistakes'; band: string; items: Weakness[]; insufficient_data?: InsufficientData[] } | null
  plan: WeeklyPlan | null
  review: { due_count: number; new_waiting: number; total: number; next_due: string | null }
  repertoire_weak: WeakRepertoireNode[]
  repertoire: RepertoireSummary
  puzzles_imported: boolean
  mindset: MindsetProfile
}


export interface CoachPrefs {
  explain_depth: 'short' | 'medium' | 'deep'
  show_mindset: boolean
  training_style: 'deep' | 'fast'
  tone: 'direct' | 'encouraging'
}

// GET /api/mindset/profile (backend/profile/mindset.py)
export interface MindsetProfile {
  games: number
  mistakes: number
  labelled: number
  min_count: number
  labels: { label: MindsetLabel; from_games: number; drill_failures: number; evidence: number; share: number; enough: boolean; puzzle_themes: string[] | null }[]
  rule_feedback: { label: MindsetLabel; confirmed: number; rejected: number; relabelled: number; wrong_rate: number }[]
  drills: { count: number; threat: { ok: number; total: number }; candidates: { ok: number; total: number }; move: { ok: number; total: number }; safety: { ok: number; total: number } }
}

// POST /api/training/{id}/drill
export interface DrillInput {
  threat: string | null
  candidates: string[]
  move: string
  safety: string | null
  seconds?: number
}
export interface DrillResult {
  steps: {
    threat: { ok: boolean | null; expected: string | null; expected_san: string | null }
    candidates: { ok: boolean; good: string[]; good_san: (string | null)[] }
    move: { ok: boolean; best: string; best_san: string | null }
    safety: { ok: boolean | null; expected: string | null; expected_san: string | null }
  }
  card: CardAnswer
}

// GET /api/benchmark/status (backend/goals/benchmark_status.py)
export interface BenchmarkBand {
  time_class: string
  band: string
  done: number
  pending: number
  failed: number
  target: number
}
export interface BenchmarkStatus {
  table: { installed: boolean; built_at?: string | null; groups?: number; source?: 'live' | 'bundled' }
  analysis: {
    state: 'running' | 'finished' | 'stopped' | 'failed' | 'stalled'
    started_at: string
    updated_at: string
    workers?: number
    per_band?: number | null
    run: { done: number; total: number; seconds_per_game?: number | null; eta_s?: number | null }
    done: number
    target: number
    bands: BenchmarkBand[]
  } | null
}

// GET /api/benchmarks?time_class= (backend/goals/benchmark_status.py, benchmark_table)
export type BenchmarkTimeClass = 'blitz' | 'rapid' | 'classical'
export interface BenchmarkQuantiles {
  p25: number | null
  median: number
  p75: number | null
}
export interface BenchmarkTable {
  status: 'ok' | 'missing' | 'benchmark_mismatch'
  detail?: Record<string, unknown>
  time_class: BenchmarkTimeClass
  band_min: number
  table: {
    installed: boolean
    built_at?: string | null
    groups?: number
    source?: 'live' | 'bundled'
    sample_source?: string | null
    window_games?: string | null
    engine_version?: string
    depth?: number
    metrics_version?: number
  }
  current?: { engine_version: string | null; depth: number; metrics_version: number }
  time_classes: BenchmarkTimeClass[]
  bands: { band: string; games: number }[]
  metrics: { metric: string; phase: string; dir: number; values: Record<string, BenchmarkQuantiles> }[]
}

// --- Trang Hồ sơ (GET /api/profile) ---
export type ProfilePhase = 'all' | 'opening' | 'middlegame' | 'endgame'
export interface MoveQuality extends Record<MoveClass, number> {
  moves: number
  blunder_rate: number
}
export interface ProfileSkill {
  metric: string
  phase: string
  value: number
  low: number | null
  high: number | null
  sample_games: number
  dir: number
  benchmark: { p25: number | null; median: number; p75: number | null } | null
}
export interface ProfileData {
  platform: 'all' | 'chesscom' | 'lichess'
  time_class: 'blitz' | 'rapid' | 'classical'
  games_requested: number | null
  window: { games: number; from: string | null; to: string | null }
  elo: { platform: 'chesscom' | 'lichess'; current: number; peak: number; history: { date: string; rating: number }[] }[]
  accuracy: Record<ProfilePhase, number | null>
  move_quality: Record<ProfilePhase, MoveQuality | null>
  skills: ProfileSkill[]
  benchmark: { status: 'ok' | 'missing' | 'benchmark_mismatch' | 'unsupported' | 'no_rating'; band: string | null }
  trend: { taken_at: string; metric: string; value: number }[]
  results: Record<'white' | 'black', { win: number; draw: number; loss: number }>
  openings: Record<'best' | 'worst', { family: string; color: 'white' | 'black'; games: number; score: number }[]>
  mindset: { games: number; top: { label: string; share: number; enough: boolean }[] }
  puzzle_ratings: ThemeRating[]
  move_notes: MoveNotesSummary
}

// --- Ghi chú nước đi ---
export type NoteIntent = 'attack' | 'defense' | 'tactic' | 'plan' | 'development' | 'prophylaxis' | 'trade' | 'time_pressure' | 'other'
export type NoteConfidence = 'sure' | 'unsure' | 'guess'
export interface MoveNote {
  ply: number
  intent: NoteIntent | null
  confidence: NoteConfidence | null
  text: string
  updated_at: string
}
export interface NoteGroup {
  n: number
  accuracy: number
  error_rate: number
  good_rate: number
}
export interface NoteInsight {
  kind: 'risky_intent' | 'overconfident' | 'underconfident' | 'mindset_link'
  intent?: NoteIntent
  label?: string
  n: number
  value: number
  puzzle_themes?: string[]
}
export interface MoveNotesSummary {
  count: number
  min_notes: number
  by_intent: Partial<Record<NoteIntent, NoteGroup>>
  by_confidence: Partial<Record<NoteConfidence, NoteGroup>>
  style: { shares: Partial<Record<NoteIntent, number>>; dominant: NoteIntent | null }
  insights: NoteInsight[]
  recent: { game_id: number; ply: number; class: string | null; intent: NoteIntent | null; confidence: NoteConfidence | null; text: string }[]
}

export type ChatProvider = 'anthropic' | 'openai' | 'gemini'
/** desktop = Claude Desktop/claude.ai; in_app = chat trong app bằng API key riêng; none = không dùng AI. */
export type ChatMode = 'desktop' | 'in_app' | 'none'
export interface ChatUsage {
  month: string
  calls: number
  cost_usd: number
}
export interface ChatSettings {
  mode: ChatMode
  provider: ChatProvider
  model: string
  monthly_limit_usd: number
  has_key: Record<ChatProvider, boolean>
  usage: ChatUsage
  /** Giá USD cho 1 triệu token. */
  models: { provider: ChatProvider; id: string; label: string; input: number; output: number }[]
}
export type ChatSettingsUpdate = Partial<Pick<ChatSettings, 'mode' | 'provider' | 'model' | 'monthly_limit_usd'>>
export interface ApiKeyCheck {
  ok: boolean
}
export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  tools: string[]
  verified: boolean | null
  model: string | null
  ts: string
}
export interface GameChat {
  sessions: { id: string; messages: ChatMessage[] }[]
  running: { session_id: string; question: string } | null
}
export type ChatEvent =
  | { type: 'started'; session_id: string }
  | { type: 'thinking' | 'checking' }
  | { type: 'tool'; name: string }
  | { type: 'done'; session_id: string; text: string; verified: boolean; unverified_items: string[]; usage: ChatUsage }
  | { type: 'error'; code: string; message: string }

// --- Study ---

export interface LocalText {
  vi: string
  en: string
}
export type StudyTopic = 'openings' | 'middlegame' | 'pawn_endgame' | 'rook_endgame'
export type StudyResult = 'win' | 'draw' | 'loss'

export interface StudyProgress {
  score: number
  done: number
  total: number
  state: 'new' | 'learning' | 'completed' | 'mastered'
}

export interface StudyExercise {
  id: string
  lesson_id: string
  lesson_title?: LocalText
  type: 'choice' | 'move' | 'wdl' | 'playout' | 'line'
  key: boolean
  prompt: LocalText
  hint: LocalText | null
  checked: 'tablebase' | 'stockfish' | 'theory' | 'review' | null
  fen: string | null
  side?: 'white' | 'black'
  last_score?: number | null
  choices?: { id: string; text: LocalText }[]
  goal?: 'win' | 'draw'
  finish?: 'mate' | 'promotion' | 'hold'
  max_moves?: number
  name?: string
  lead?: string[]
  user_moves?: number
}

export interface StudyStep {
  uci: string
  san: string
  fen: string
  note?: LocalText
}

export interface StudySection {
  title: LocalText
  body: LocalText
  fen: string | null
  steps: StudyStep[]
  orientation: 'white' | 'black'
  branches: { moves: string[]; outcome: 'white' | 'black' | 'draw' | null; body: LocalText; steps: StudyStep[] }[]
  asides: { kind: 'story' | 'tip'; title: LocalText; body: LocalText; sources: { title: string; url: string }[] }[]
}

export interface StudyOverview {
  about: LocalText
  white: LocalText
  black: LocalText
  strengths: LocalText[]
  weaknesses: LocalText[]
  principles: LocalText[]
  fen: string | null
  orientation: 'white' | 'black'
}

export interface StudyLesson {
  id: string
  topic: StudyTopic
  level: number
  title: LocalText
  intro: LocalText
  overview: StudyOverview
  sources: string[]
  draft: boolean
  requires: { id: string; title: LocalText }[]
  sections: StudySection[]
  exercises: StudyExercise[]
  progress: StudyProgress
}

export type OpeningCharacter = 'open' | 'semi_open' | 'closed' | 'semi_closed'

export interface StudyLessonSummary {
  id: string
  topic: StudyTopic
  level: number
  title: LocalText
  intro: LocalText
  draft: boolean
  openings: { families: string[]; color: 'white' | 'black' }[]
  opening: { group: string; first_move: string | null; character: OpeningCharacter | null } | null
  repertoire_times: number
  cover: { fen: string | null; orientation: 'white' | 'black' }
  progress: StudyProgress & { needs_review: boolean }
  impact: {
    metric: 'score' | 'avg_wp_drop'
    before: { value: number; games: number }
    after: { value: number; games: number }
  } | null
}

export interface StudyTopicSummary {
  topic: StudyTopic
  score: number
  lessons: number
  started: number
  completed: number
  mastered: number
}

export interface StudySummary {
  topics: StudyTopicSummary[]
  lessons: StudyLessonSummary[]
  due_count: number
  activity: { week_exercises: number; week_minutes: number; reviews: number; review_rate: number | null }
  history: ({ date: string } & Record<StudyTopic, number>)[]
  mastery: { score: number; days: number }
}

export type QuizKind = 'name' | 'next_move' | 'sequence' | 'why' | 'idea' | 'result' | 'lesson' | 'best_move' | 'moves_of' | 'plan' | 'character'

/** Câu trắc nghiệm tổng hợp, sinh từ nội dung bài học; đáp án chỉ có sau khi trả lời. */
export interface QuizQuestion {
  id: string
  kind: QuizKind
  topic: StudyTopic
  lesson_id: string
  lesson_title: LocalText
  fen: string | null
  side: 'white' | 'black' | null
  last_move: string | null
  line: string[]
  prompt: LocalText | null
  params: { name?: string | null; move?: string }
  choices: { id: string; text: LocalText }[]
}

export interface QuizAnswer {
  correct: boolean
  answer: string
  explanation: LocalText | null
}

export interface DrillResultInput {
  kind: 'quiz' | 'coords'
  variant: string
  correct: number
  total: number
  seconds: number
}

export interface StudyDrills {
  quiz_count: number
  coords_seconds: number[]
  stats: { kind: 'quiz' | 'coords'; variant: string; plays: number; best: number; correct: number; total: number }[]
}

/** Lý do gợi ý: `kind` chọn câu trong i18n (`study.reason.*`), các số liệu đi kèm thay vào câu. */
export interface StudyReason {
  kind: 'opening_result' | 'repertoire' | 'metric' | 'endgame_kind' | 'positions' | 'puzzle' | 'path'
  examples: { game_id: number; ply: number }[]
  [key: string]: unknown
}

export interface StudyRecommendation {
  lesson_id: string
  topic: StudyTopic
  level: number
  title: LocalText
  progress: StudyProgress
  prerequisite_for: LocalText | null
  reasons: StudyReason[]
}

export interface StudyRecommendations {
  personalized: boolean
  games: number
  items: StudyRecommendation[]
}

export interface StudyAttemptInput {
  tries: number
  hint: boolean
  source: 'lesson' | 'review'
  seconds: number
}

export interface StudyAnswer {
  correct: boolean
  final: boolean
  solution: string | { uci: string; san: string }[] | null
  explanation: LocalText | null
  score: number
}

export interface StudyMove {
  status: 'continue' | 'done' | 'failed' | 'other_theory'
  reason: string | null
  move_san: string
  reply: { uci: string; san: string } | null
  good_moves: string[]
  method: 'tablebase' | 'engine' | null
  notes: LocalText[]
  explanation: LocalText | null
  score?: number
}
