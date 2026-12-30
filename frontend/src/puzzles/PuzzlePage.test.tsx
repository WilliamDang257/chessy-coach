import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import { api } from '../api/client'
import type { Puzzle, PuzzleStoreStatus } from '../api/types'
import { PuzzlePage } from './PuzzlePage'

const PUZZLE: Puzzle = {
  id: 'p1',
  fen: '6k1/5ppp/8/8/8/r7/5PPP/3R2K1 b - - 0 1',
  start_fen: '6k1/5ppp/8/8/8/8/r4PPP/3R2K1 w - - 1 2',
  opponent_move: { uci: 'a3a2', san: 'Ra2' },
  solution: ['d1d8'],
  solution_san: ['Rd8#'],
  to_move: 'white',
  rating: 1234,
  popularity: 95,
  nb_plays: 5000,
  themes: ['backRankMate', 'mateIn1'],
  opening_tags: [],
}
const READY: PuzzleStoreStatus = { count: 100, imported_at: '2026-12-18T10:00:00Z', importing: null, error: null }

describe('PuzzlePage', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
    vi.spyOn(api, 'puzzleRatings').mockResolvedValue([])
  })
  afterEach(() => vi.restoreAllMocks())

  it('offers to load the puzzle store when it is empty', async () => {
    vi.spyOn(api, 'puzzleStatus').mockResolvedValue({ ...READY, count: 0, imported_at: null })
    const start = vi.spyOn(api, 'importPuzzles').mockResolvedValue({ ...READY, started: true })
    const user = userEvent.setup()
    render(<PuzzlePage themes={[]} />)
    await user.click(await screen.findByRole('button', { name: 'Load puzzle store' }))
    expect(start).toHaveBeenCalled()
  })

  it('loads puzzles for the themes and records a revealed attempt as a loss', async () => {
    vi.spyOn(api, 'puzzleStatus').mockResolvedValue(READY)
    const load = vi
      .spyOn(api, 'puzzles')
      .mockResolvedValue({ rating_range: [1100, 1400], rating_group: 'mate', available: 1, puzzles: [PUZZLE] })
    const attempt = vi
      .spyOn(api, 'puzzleAttempt')
      .mockResolvedValue({ puzzle_id: 'p1', solved: false, ratings: [{ group: 'overall', before: 1500, after: 1450 }] })
    const user = userEvent.setup()
    render(<PuzzlePage themes={['mateIn1']} />)
    expect(await screen.findByText(/White to move/)).toBeInTheDocument()
    expect(load).toHaveBeenCalledWith({ themes: ['mateIn1'] })
    expect(screen.getByText('Rating 1100–1400')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^Fork/ })).toHaveAttribute('aria-pressed', 'false')

    await user.click(screen.getByRole('button', { name: 'Show solution' }))
    expect(screen.getByText(/Rd8#/)).toBeInTheDocument()
    await waitFor(() => expect(attempt).toHaveBeenCalledWith('p1', expect.objectContaining({ solved: false, revealed: true })))
    expect(await screen.findByText('Overall: 1500 → 1450')).toBeInTheDocument()
    expect(screen.getByText('0/1')).toBeInTheDocument() // lượt này: chưa giải đúng bài nào

    await user.click(screen.getByRole('button', { name: /^Fork/ }))
    expect(load).toHaveBeenLastCalledWith({ themes: ['fork'] })
    await user.click(screen.getByRole('button', { name: 'Endgame' }))
    expect(load).toHaveBeenLastCalledWith({ themes: ['fork', 'endgame'] })
  })
})
