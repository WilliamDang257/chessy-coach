import type { GameDetail } from '../api/types'

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'

// 1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6?? (bỏ lỡ chiếu hết Qxf7#) — người dùng cầm Đen.
export const GAME: GameDetail = {
  id: 7,
  platform: 'local',
  platform_game_id: null,
  source: 'import',
  played_at: '2026-11-30T10:00:00Z',
  time_class: 'blitz',
  color: 'black',
  result: 'loss',
  termination: 'checkmate',
  eco: 'C20',
  opening_name: "King's Pawn Game",
  white_name: 'opp',
  black_name: 'me',
  user_elo: 1500,
  opp_elo: 1520,
  counts_for_metrics: true,
  left_theory_ply: 3,
  analysis_status: 'done',
  headers: {},
  start_fen: START,
  moves: [
    { ply: 1, uci: 'e2e4', san: 'e4', fen: 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1' },
    { ply: 2, uci: 'e7e5', san: 'e5', fen: 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2' },
    { ply: 3, uci: 'd1h5', san: 'Qh5', fen: 'rnbqkbnr/pppp1ppp/8/4p2Q/4P3/8/PPPP1PPP/RNB1KBNR b KQkq - 1 2' },
    { ply: 4, uci: 'b8c6', san: 'Nc6', fen: 'r1bqkbnr/pppp1ppp/2n5/4p2Q/4P3/8/PPPP1PPP/RNB1KBNR w KQkq - 2 3' },
    { ply: 5, uci: 'f1c4', san: 'Bc4', fen: 'r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3' },
    { ply: 6, uci: 'g8f6', san: 'Nf6', fen: 'r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4' },
  ],
  analysis: [
    {
      ply: 6,
      is_user_move: true,
      phase: 'opening',
      class: 'blunder',
      missed_tactic: false,
      wp_drop: 49.87,
      best_uci: 'd8e7',
      best_san: 'Qe7',
      eval_after: { cp: null, mate: -1 },
      eval_best: { cp: -30, mate: null },
      top_lines: [],
      clock_ms: null,
      engine_version: 'Stockfish 19',
      depth: 20,
    },
  ],
  mistakes: [
    {
      id: 1,
      ply: 6,
      kind: 'blunder',
      phase: 'opening',
      motif: 'mate',
      mindset: 'no_blunder_check',
      mindset_confidence: 'medium',
      comment: {
        template: 'comment.blunder',
        params: { played: 'Nf6', best: 'Qe7', best_eval: '-0.3', played_eval: '#-1', wp_drop: 49.87 },
      },
    },
  ],
}
