import { beforeEach, describe, expect, it } from 'vitest'
import i18n from '../i18n'
import type { ChatPack } from '../api/types'
import { renderChatPack } from './chatPack'

const PACK: ChatPack = {
  scope: 'game',
  game_id: 7,
  language: 'en',
  depth: 'medium',
  instructions: 'You are a personal chess coach.',
  game: {
    game_id: 7,
    platform: 'lichess',
    played_at: '2026-12-01T10:00:00Z',
    result: 'loss',
    termination: 'checkmate',
    color: 'black',
    time_class: 'rapid',
    time_control: '600',
    players: { user: { name: 'willy', elo: 1500 }, opponent: { name: 'bob', elo: null } },
    opening: { eco: 'C23', name: "Bishop's Opening", left_theory_at_ply: 3 },
    plies: 7,
    analysis_status: 'done',
    turning_points: [
      { ply: 6, number: '3...', by: 'user', san: 'Nf6', best_san: 'g6', phase: 'opening', class: 'blunder', wp_drop: 49.9, motif: 'mate' },
    ],
    eval_curve: [
      [6, -150],
      [7, -1000],
    ],
    user_wp_loss_by_phase: { opening: 49.9, middlegame: 0, endgame: 0 },
    weakest_phase: 'opening',
    user_best_position: { ply: 2, number: '1...', user_win_pct: 48.2 },
  },
  pgn: '[White "bob"]\n\n1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0',
  moves: [
    {
      game_id: 7,
      ply: 6,
      analyzed: true,
      move: { san: 'Nf6', uci: 'g8f6', number: '3...' },
      by: 'user',
      phase: 'opening',
      class: 'blunder',
      wp_before: 45.1,
      wp_after: 0.3,
      best_lines: [{ san: ['g6'], wp: 44.9 }],
      layers: {
        tactical: { refutation: { san: ['Qxf7#'], motifs: ['mate', 'mateIn1'] } },
        plan: [{ idea: 'castle' }],
      },
      mindset: { label: 'no_blunder_check', confidence: 'medium', phrasing: 'You may have not checked the threat.' },
      user_note: { intent: 'development', text: 'just developing' },
      training: { retry_ply: 6, puzzle_themes: ['mateIn1'] },
      source: { engine: 'Stockfish 19', depth: 12 },
      presentation: { template: 'move_explanation_v1', sections: [0, 1, 3, 4, 7, 9, 10, 11], variant: 'mistake', depth: 'medium' },
      fen_before: 'r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3',
      clock_ms: 583000,
    },
  ],
  suggested_questions: [
    { id: 'overview', ply: null, text: 'Which turning point made me lose this game?' },
    { id: 'training', ply: null, text: 'What puzzles should I practise from this game?' },
  ],
}

describe('renderChatPack', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
  })

  it('renders instructions, game info, PGN, turning points, moves and questions', () => {
    const text = renderChatPack(i18n.t, PACK)
    expect(text).toContain('# Game #7 analysis — data from the ChessCoach app (Stockfish)')
    expect(text).toContain('## Instructions for the AI (read first)\n\nYou are a personal chess coach.')
    expect(text).toContain('“you” means the user')
    expect(text).toContain('The user plays Black: willy (1500) vs bob')
    expect(text).toContain("Opening: C23 Bishop's Opening · Left theory at move 2.")
    expect(text).toContain('```\n[White "bob"]\n\n1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0\n```')
    expect(text).toContain('3... -1.5 · 4. -10.0')
    expect(text).toMatch(/\| 3\.\.\. \| .+ \| Nf6 \| g6 \| blunder \(.+\) \| 49\.9 \|/)

    expect(text).toContain('### 3... Nf6 · ')
    expect(text).toContain('`r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3`')
    expect(text).toContain('Clock left: 9:43')
    expect(text).toContain('Qxf7#')
    expect(text).toContain('g6 (44.9%)')
    expect(text).toContain('Hypothesis, confidence medium (ask the user before stating it): You may have not checked the threat.')
    expect(text).toContain('“just developing”')
    expect(text).toContain('Stockfish 19')
    expect(text).toContain('1. Which turning point made me lose this game?\n2. What puzzles should I practise')
    expect(text).not.toMatch(/\{\{|explain\.|chatPack\./) // không còn khóa i18n hay chỗ trống chưa điền
  })

  it('renders a single-move pack and an unanalysed game', async () => {
    await i18n.changeLanguage('vi')
    const one = renderChatPack(i18n.t, { ...PACK, scope: 'move', suggested_questions: undefined })
    expect(one).toContain('# Ván #7, nước 3... Nf6')
    expect(one).toContain('## Nước được hỏi')
    expect(one).not.toContain('Bước ngoặt')

    const raw = renderChatPack(i18n.t, { ...PACK, game: { ...PACK.game, analysis_status: 'pending' }, moves: [], suggested_questions: undefined })
    expect(raw).toContain('Ván chưa được phân tích')
    expect(raw).not.toContain('Chi tiết các nước sai')
  })
})
