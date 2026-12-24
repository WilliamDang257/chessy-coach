import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import { api } from '../api/client'
import type { Explanation, Settings } from '../api/types'
import { ExplainPanel } from './ExplainPanel'

// Ván thật đã gây ra lỗi "thiếu thông tin": 57... Qxd4+?? trong tàn cuộc hậu-tốt (người dùng cầm Đen).
const BLUNDER: Explanation = {
  game_id: 7,
  ply: 114,
  analyzed: true,
  move: { uci: 'c3d4', san: 'Qxd4+', number: '57...' },
  by: 'user',
  phase: 'endgame',
  class: 'blunder',
  wp_before: 100,
  wp_after: 53.6,
  best_lines: [{ san: ['e3', 'Kf6', 'e2'], wp: 100 }],
  layers: {
    direct: [
      { type: 'check', piece: 'q', to: 'd4' },
      { type: 'capture', piece: 'q', to: 'd4', captured: 'P', see: -8, by: { piece: 'K', square: 'e5' } },
    ],
    tactical: { refutation: { san: ['Kxd4'], motifs: [] } },
    positional: { deltas: [{ type: 'unstoppable_pawn_lost', side: 'own', square: 'e4', promotes_in: 3 }] },
    plan: [{ piece: 'Pe4', target: 'e3' }, { idea: 'push_passed_pawn', squares: ['e4'] }],
    principle: [{ id: 'check_hanging_pieces', puzzle_themes: ['hangingPiece'] }],
  },
  mindset: {
    label: 'time_panic',
    confidence: 'high',
    phrasing: 'You may have panicked in time trouble',
    question: 'Is there a safe, simple move?',
    habit: 'Keep a time reserve.',
  },
  training: { retry_ply: 114, puzzle_themes: ['hangingPiece'] },
  source: { engine: 'Stockfish 17', depth: 18 },
  presentation: { template: 'move_explanation_v1', sections: [0, 1, 2, 3, 4, 6, 7, 9, 10, 11], variant: 'mistake', depth: 'medium' },
}

/** Phần tử có đúng nội dung này (ký hiệu nước là nút riêng nên câu bị tách thành nhiều phần tử). */
const byText = (tag: string, text: string) => screen.getByText((_, el) => el?.tagName === tag && el.textContent === text)

function mockSettings(depth: 'short' | 'medium' | 'deep' = 'medium') {
  vi.spyOn(api, 'settings').mockResolvedValue({ coach_prefs: { explain_depth: depth } } as unknown as Settings)
}

describe('ExplainPanel', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
  })
  afterEach(() => vi.restoreAllMocks())

  it('renders every section the backend sends', async () => {
    mockSettings()
    vi.spyOn(api, 'explain').mockResolvedValue(BLUNDER)
    const onRetry = vi.fn()
    const user = userEvent.setup()
    render(<ExplainPanel gameId={7} ply={114} userIsWhite={false} onRetry={onRetry} />)
    expect(await screen.findByText('57... Qxd4+')).toBeInTheDocument()
    expect(screen.getByText(/your winning chances 100% → 53.6%/)).toBeInTheDocument()
    // Tóm tắt dùng sự kiện quan trọng nhất, có quân ăn lại.
    expect(screen.getAllByText('♛d4 takes ♙d4 but ♔e5 recaptures, losing about 8 points.')).toHaveLength(2)
    expect(byText('LI', 'The opponent punishes with: Kxd4')).toBeInTheDocument()
    expect(byText('LI', 'e3 Kf6 e2 — 100%')).toBeInTheDocument()
    expect(screen.getByText('Your pawn on e4 can now be stopped.')).toBeInTheDocument()
    expect(screen.getByText('♟e4 → e3')).toBeInTheDocument()
    expect(screen.getByText('Push the passed pawn (e4).')).toBeInTheDocument()
    expect(screen.getByText('Source: Stockfish 17, depth 18.')).toBeInTheDocument()
    // Mục 8 không nằm trong sections nên không hiển thị.
    expect(screen.queryByText('Principles')).not.toBeInTheDocument()
    // Hỏi trước, chẩn đoán sau (T2).
    expect(screen.queryByText('You may have panicked in time trouble')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Show diagnosis' }))
    expect(screen.getByText('You may have panicked in time trouble')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Practise puzzles/ })).toHaveAttribute('href', '#/puzzles?themes=hangingPiece')
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(onRetry).toHaveBeenCalledWith(114)
    expect(api.explain).toHaveBeenCalledWith(7, 114, 'medium')
  })

  it('uses the coaching depth and lets the user change it', async () => {
    mockSettings('short')
    const spy = vi.spyOn(api, 'explain').mockResolvedValue(BLUNDER)
    const user = userEvent.setup()
    render(<ExplainPanel gameId={7} ply={114} userIsWhite={false} />)
    await screen.findByText('57... Qxd4+')
    expect(spy).toHaveBeenCalledWith(7, 114, 'short')
    await user.click(screen.getByRole('button', { name: 'Deep' }))
    await waitFor(() => expect(spy).toHaveBeenLastCalledWith(7, 114, 'deep'))
  })

  it('words opponent moves from the user side, lower case mid-sentence', async () => {
    mockSettings()
    vi.spyOn(api, 'explain').mockResolvedValue({
      ...BLUNDER,
      by: 'opponent',
      class: undefined,
      analyzed: false,
      layers: { positional: { deltas: [{ type: 'mobility_down', side: 'opponent', before: 20, after: 14 }] } },
      mindset: { question: 'What does my opponent want?', for: 'opponent_move' },
      presentation: { template: 'move_explanation_v1', sections: [0, 6, 9], variant: 'opponent', depth: 'medium' },
    })
    render(<ExplainPanel gameId={7} ply={113} userIsWhite={false} />)
    expect(await screen.findByText(/not been analysed by Stockfish/)).toBeInTheDocument()
    expect(screen.getByText('Mobility of you: 20 → 14 moves.')).toBeInTheDocument()
    expect(screen.getByText('Ask yourself: What does my opponent want?')).toBeInTheDocument()
  })

  it('highlights move symbols and reports the clicked move with its starting position', async () => {
    mockSettings()
    vi.spyOn(api, 'explain').mockResolvedValue(BLUNDER)
    const onPickMove = vi.fn()
    const user = userEvent.setup()
    const { rerender } = render(<ExplainPanel gameId={7} ply={114} userIsWhite={false} onPickMove={onPickMove} />)
    await screen.findByText('57... Qxd4+')
    await user.click(screen.getByRole('button', { name: 'Kxd4' }))
    expect(onPickMove).toHaveBeenLastCalledWith({ id: 'refutation', from: 'after', san: ['Kxd4'], index: 0 })
    await user.click(screen.getByRole('button', { name: 'Kf6' }))
    expect(onPickMove).toHaveBeenLastCalledWith({ id: 'best-0', from: 'before', san: ['e3', 'Kf6', 'e2'], index: 1 })
    rerender(<ExplainPanel gameId={7} ply={114} userIsWhite={false} onPickMove={onPickMove} picked={{ id: 'best-0', index: 1 }} />)
    expect(screen.getByRole('button', { name: 'Kf6' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'e3' })).toHaveAttribute('aria-pressed', 'false')
  })
})
