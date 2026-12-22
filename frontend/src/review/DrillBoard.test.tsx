import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import type { DrillResult, ReviewCard } from '../api/types'
import i18n from '../i18n'
import { DrillBoard } from './DrillBoard'

const CARD: ReviewCard = {
  id: 3,
  kind: 'mistake',
  source: 'app',
  fen: 'r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 0 1',
  answer: ['g7g6'],
  answer_san: ['g6'],
  to_move: 'black',
  due: '2026-12-18T10:00:00Z',
  reps: 0,
  lapses: 0,
}

const RESULT: DrillResult = {
  steps: {
    threat: { ok: true, expected: 'h5f7', expected_san: 'Qxf7#' },
    candidates: { ok: true, good: ['g7g6'], good_san: ['g6'] },
    move: { ok: false, best: 'g7g6', best_san: 'g6' },
    safety: { ok: true, expected: 'h5f7', expected_san: 'Qxf7#' },
  },
  card: { card_id: 3, rating: 'again', due: '2026-12-18T10:10:00Z', state: 'learning' },
}

describe('DrillBoard', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
  })
  afterEach(() => vi.restoreAllMocks())

  it('walks the four steps and shows the graded result', async () => {
    const drill = vi.spyOn(api, 'drill').mockResolvedValue(RESULT)
    const onDone = vi.fn()
    const user = userEvent.setup()
    const { container } = render(<DrillBoard card={CARD} onDone={onDone} />)
    const square = (s: string) => container.querySelector(`#drill-card-square-${s}`) as HTMLElement
    const clickMove = async (a: string, b: string) => {
      await user.click(square(a))
      await user.click(square(b))
    }

    await clickMove('h5', 'f7') // đe dọa của đối thủ
    await user.click(screen.getByRole('button', { name: 'Next' }))
    await clickMove('g7', 'g6')
    await clickMove('e1', 'e2') // không hợp lệ (không phải quân bên đi): bỏ qua
    expect(screen.getByText('g6')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Next' }))
    await clickMove('g8', 'f6')
    expect(screen.getByText('Nf6')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Next' }))
    await clickMove('h5', 'f7')
    await user.click(screen.getByRole('button', { name: 'Check' }))

    expect(drill).toHaveBeenCalledWith(3, expect.objectContaining({
      threat: 'h5f7', candidates: ['g7g6'], move: 'g8f6', safety: 'h5f7',
    }))
    expect(await screen.findByText(/the threat was Qxf7#/)).toBeInTheDocument()
    expect(screen.getByText(/best move: g6/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Next card' }))
    expect(onDone).toHaveBeenCalledWith(RESULT.card)
  }, 15_000) // ~14 lần bấm trên bàn cờ: chạy cùng cả bộ test thì vượt mốc mặc định 5 s

  it('accepts "no threat" and "safe" answers', async () => {
    const drill = vi.spyOn(api, 'drill').mockResolvedValue(RESULT)
    const user = userEvent.setup()
    const { container } = render(<DrillBoard card={CARD} onDone={() => {}} />)
    const square = (s: string) => container.querySelector(`#drill-card-square-${s}`) as HTMLElement
    await user.click(screen.getByRole('button', { name: 'No real threat' }))
    await user.click(square('g7'))
    await user.click(square('g6'))
    await user.click(screen.getByRole('button', { name: 'Next' }))
    await user.click(square('g7'))
    await user.click(square('g6'))
    await user.click(screen.getByRole('button', { name: 'Next' }))
    await user.click(screen.getByRole('button', { name: 'Safe' }))
    expect(drill).toHaveBeenCalledWith(3, expect.objectContaining({ threat: null, move: 'g7g6', safety: null }))
  })
})
