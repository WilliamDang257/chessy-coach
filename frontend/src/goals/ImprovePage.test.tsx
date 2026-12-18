import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import type { Goal, ImproveData, WeeklyPlan } from '../api/types'
import i18n from '../i18n'
import { ImprovePage } from './ImprovePage'

const GOAL: Goal = {
  goal_id: 1,
  target_elo: 1800,
  platform: 'lichess',
  time_class: 'rapid',
  deadline: '2027-06-01',
  minutes_per_week: 300,
  baseline_at: '2026-12-17T00:00:00Z',
  status: 'active',
  created_at: '2026-12-17T00:00:00Z',
  current_elo: 1720,
  target_lichess_elo: 1800,
  target_band: '1800-1900',
}

const PLAN: WeeklyPlan = {
  plan_id: 3,
  goal_id: 1,
  week_start: '2026-12-14',
  author: 'rules',
  note: null,
  updated_at: '2026-12-14T00:00:00Z',
  budget: { minutes_per_week: 300, review_cards_due: 10, review_minutes: 10, puzzle_minutes: 290, minutes_per_puzzle: 2, max_puzzles: 145 },
  focus: [
    { rank: 1, metric: 'blunders_per_game', phase: 'middlegame', puzzle_themes: ['fork', 'middlegame'], suggested_count: 60,
      done_count: 15, rating_group: 'fork', puzzle_rating: 1540 },
    { rank: 2, metric: 'conversion_rate', phase: 'all', puzzle_themes: ['advantage', 'endgame'], suggested_count: 27,
      done_count: 0, rating_group: 'overall', puzzle_rating: 1500 },
  ],
}

const DATA: ImproveData = {
  goal: GOAL,
  weaknesses: {
    source: 'mistakes',
    band: '1800-1900',
    items: [
      { metric: 'blunders_per_game', phase: 'middlegame', priority: 0.8, focus_topics: ['fork'], puzzle_themes: ['fork', 'middlegame'],
        count: 8, sample_games: 10,
        examples: [{ game_id: 7, ply: 24, kind: 'blunder', motif: 'fork', phase: 'middlegame', played_at: '2026-12-01T10:00:00Z', opponent: 'bob' }] },
    ],
    insufficient_data: [{ reason: 'missing' }],
  },
  plan: PLAN,
  review: { due_count: 4, total: 20, next_due: null },
  repertoire_weak: [
    { id: 9, color: 'white', fen: '', ply: 5, move_uci: 'f1c4', move_san: 'Bc4', times: 6, share: 0.8, score: 0.4, engine_ok: false,
      wp_drop: 12, best_uci: 'd2d4', best_san: 'd4', user_status: null },
  ],
  puzzles_imported: true,
}

describe('ImprovePage', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
  })
  afterEach(() => vi.restoreAllMocks())

  it('shows weaknesses, weekly focus, due cards and weak repertoire', async () => {
    vi.spyOn(api, 'improve').mockResolvedValue(DATA)
    render(<ImprovePage />)
    expect(await screen.findByText('Where you are weak')).toBeInTheDocument()
    expect(screen.getByText(/8 times in 10 games/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '12... vs bob (2026-12-01)' })).toHaveAttribute('href', '#/games/7?ply=24')
    expect(screen.getByText('15/60 puzzles')).toBeInTheDocument()
    expect(screen.getByText(/up to 145 puzzles/)).toBeInTheDocument()
    const practice = screen.getAllByRole('link', { name: 'Practice puzzles' })
    expect(practice[0]).toHaveAttribute('href', '#/puzzles?themes=fork,middlegame')
    expect(screen.getByText(/4 cards due · 20 cards in total/)).toBeInTheDocument()
    expect(screen.getByText(/you usually play 3.Bc4 \(6 times\); the engine prefers d4/)).toBeInTheDocument()
  })

  it('edits the plan and pins a repertoire move', async () => {
    vi.spyOn(api, 'improve').mockResolvedValue(DATA)
    const save = vi.spyOn(api, 'savePlan').mockResolvedValue({ ...PLAN, author: 'app', focus: [PLAN.focus[0]] })
    const pin = vi.spyOn(api, 'setRepertoireStatus').mockResolvedValue(DATA.repertoire_weak[0])
    const user = userEvent.setup()
    render(<ImprovePage />)
    await user.click(await screen.findByRole('button', { name: 'Edit focus' }))
    await user.click(screen.getAllByRole('button', { name: 'Remove' })[1])
    const count = screen.getByLabelText('Puzzles this week')
    await user.clear(count)
    await user.type(count, '40')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(save).toHaveBeenCalledWith(1, [{ metric: 'blunders_per_game', phase: 'middlegame', puzzle_themes: ['fork', 'middlegame'], suggested_count: 40 }])
    expect(await screen.findByText('edited by you', { exact: false })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Pin' }))
    expect(pin).toHaveBeenCalledWith(9, 'pinned')
  })

  it('asks for a goal when there is none', async () => {
    vi.spyOn(api, 'improve').mockResolvedValue({ ...DATA, goal: null, weaknesses: null, plan: null, repertoire_weak: [] })
    render(<ImprovePage />)
    expect(await screen.findByText(/No goal yet/)).toBeInTheDocument()
  })
})
