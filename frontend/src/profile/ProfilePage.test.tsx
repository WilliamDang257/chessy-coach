import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import type { ProfileData } from '../api/types'
import i18n from '../i18n'
import { ProfilePage } from './ProfilePage'

const Q = { moves: 100, best: 40, good: 45, inaccuracy: 8, mistake: 4, blunder: 3, blunder_rate: 0.03 }

const DATA: ProfileData = {
  platform: 'all',
  time_class: 'rapid',
  games_requested: 100,
  window: { games: 12, from: '2026-11-01', to: '2026-12-18' },
  elo: [{ platform: 'lichess', current: 1720, peak: 1801, history: [{ date: '2026-10-01', rating: 1650 }, { date: '2026-12-01', rating: 1720 }] }],
  accuracy: { all: 82.4, opening: 91.0, middlegame: 78.2, endgame: null },
  move_quality: { all: Q, opening: Q, middlegame: Q, endgame: null },
  skills: [
    { metric: 'blunders_per_game', phase: 'all', value: 0.8, low: 0.6, high: 1.0, sample_games: 12, dir: -1, benchmark: { p25: 0.5, median: 1.1, p75: 1.4 } },
    { metric: 'conversion_rate', phase: 'all', value: 0.5, low: null, high: null, sample_games: 12, dir: 1, benchmark: { p25: 0.6, median: 0.7, p75: 0.8 } },
  ],
  benchmark: { status: 'ok', band: '1700-1800' },
  trend: [],
  results: { white: { win: 4, draw: 1, loss: 1 }, black: { win: 2, draw: 0, loss: 4 } },
  openings: { best: [{ family: 'Italian Game', color: 'white', games: 4, score: 0.75 }], worst: [] },
  mindset: { games: 12, top: [{ label: 'no_blunder_check', share: 0.45, enough: true }] },
  puzzle_ratings: [],
  move_notes: { count: 0, min_notes: 5, by_intent: {}, by_confidence: {}, style: { shares: {}, dominant: null }, insights: [], recent: [] },
}

const NOTES: ProfileData['move_notes'] = {
  count: 7,
  min_notes: 5,
  by_intent: { attack: { n: 6, accuracy: 61.2, error_rate: 0.5, good_rate: 0.33 }, plan: { n: 1, accuracy: 90, error_rate: 0, good_rate: 1 } },
  by_confidence: { sure: { n: 7, accuracy: 65, error_rate: 0.43, good_rate: 0.4 } },
  style: { shares: { attack: 0.857, plan: 0.143 }, dominant: 'attack' },
  insights: [{ kind: 'risky_intent', intent: 'attack', n: 6, value: 0.5, puzzle_themes: ['hangingPiece'] }],
  recent: [{ game_id: 7, ply: 24, class: 'blunder', intent: 'attack', confidence: 'sure', text: 'I thought the rook was trapped' }],
}

describe('ProfilePage', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
  })
  afterEach(() => vi.restoreAllMocks())

  it('shows headline numbers, move quality and benchmark verdicts', async () => {
    vi.spyOn(api, 'profile').mockResolvedValue(DATA)
    render(<ProfilePage />)
    expect(await screen.findByText('82.4%')).toBeInTheDocument()
    expect(screen.getByText('3.0%')).toBeInTheDocument() // blunder rate
    expect(screen.getByText('peak 1801')).toBeInTheDocument()
    expect(screen.getByText('Compared with Lichess players in the 1700-1800 band')).toBeInTheDocument()
    expect(screen.getByText(/Better/)).toBeInTheDocument() // 0.8 blunders/game < median 1.1
    expect(screen.getByText(/Worse/)).toBeInTheDocument() // conversion 50% < 70%
    expect(screen.getByText('Italian Game')).toBeInTheDocument()
  })

  it('summarises move notes with insights and links', async () => {
    vi.spyOn(api, 'profile').mockResolvedValue({ ...DATA, move_notes: NOTES })
    render(<ProfilePage />)
    expect(await screen.findByText('Leans towards: Attack')).toBeInTheDocument()
    expect(screen.getByText('When playing for “Attack”, 50% of moves are mistakes/blunders.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Practise puzzles on this theme/ })).toHaveAttribute('href', '#/puzzles?themes=hangingPiece')
    expect(screen.getByRole('link', { name: 'Game #7 · move 12...' })).toHaveAttribute('href', '#/games/7?ply=24')
    expect(screen.getByText('I thought the rook was trapped')).toBeInTheDocument()
  })

  it('reloads with the chosen range', async () => {
    const spy = vi.spyOn(api, 'profile').mockResolvedValue(DATA)
    render(<ProfilePage />)
    await screen.findByText('82.4%')
    expect(spy).toHaveBeenLastCalledWith({ platform: 'all', time_class: '', games: '100' })
    await userEvent.selectOptions(screen.getByLabelText('Range'), 'all')
    expect(spy).toHaveBeenLastCalledWith({ platform: 'all', time_class: '', games: 'all' })
  })
})
