import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import { api } from '../api/client'
import type { ReviewCard } from '../api/types'
import { ReviewPage } from './ReviewPage'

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
  game: {
    game_id: 9,
    ply: 6,
    played_san: 'Nf6',
    mistake_kind: 'blunder',
    motif: null,
    mindset: null,
    white: 'Anna',
    black: 'Me',
    played_at: '2026-12-01T10:00:00Z',
  },
}

describe('ReviewPage', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
  })
  afterEach(() => vi.restoreAllMocks())

  it('shows the game context and records a revealed card as wrong', async () => {
    vi.spyOn(api, 'dueCards')
      .mockResolvedValueOnce({ due_count: 1, new_waiting: 0, total: 1, next_due: null, cards: [CARD] })
      .mockResolvedValue({ due_count: 0, new_waiting: 0, total: 1, next_due: '2026-12-19T10:00:00Z', cards: [] })
    const answer = vi
      .spyOn(api, 'answerCard')
      .mockResolvedValue({ card_id: 3, rating: 'again', due: '2026-12-18T10:10:00Z', state: 'learning' })
    const user = userEvent.setup()
    render(<ReviewPage />)
    expect(await screen.findByText(/you played 3\.\.\. Nf6 in this position/)).toBeInTheDocument()
    expect(screen.getByRole('progressbar', { name: '1 cards due · 1 cards in total' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Show solution' }))
    expect(screen.getByText('g6')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Next card' }))
    await waitFor(() => expect(answer).toHaveBeenCalledWith(3, expect.objectContaining({ correct: false })))
    expect(await screen.findByText(/All due cards reviewed/)).toBeInTheDocument()
  })

  it('says how many new cards are waiting for the next days', async () => {
    vi.spyOn(api, 'dueCards').mockResolvedValue({ due_count: 1, new_waiting: 458, total: 474, next_due: null, cards: [CARD] })
    render(<ReviewPage />)
    expect(await screen.findByText(/New cards come out a few per day/)).toBeInTheDocument()
    expect(screen.getByText('458')).toBeInTheDocument()
  })

  it('explains where cards come from when there are none', async () => {
    vi.spyOn(api, 'dueCards').mockResolvedValue({ due_count: 0, new_waiting: 0, total: 0, next_due: null, cards: [] })
    render(<ReviewPage />)
    expect(await screen.findByText(/No review cards yet/)).toBeInTheDocument()
  })
})
