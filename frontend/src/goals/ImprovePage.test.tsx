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
  review: { due_count: 4, new_waiting: 0, total: 20, next_due: null },
  repertoire_weak: [
    { id: 9, color: 'white', fen: '', ply: 5, move_uci: 'f1c4', move_san: 'Bc4', times: 6, share: 0.8, score: 0.4, engine_ok: false,
      wp_drop: 12, best_uci: 'd2d4', best_san: 'd4', user_status: null,
      line: ['e4', 'e5', 'Nf3', 'Nc6'], opening: 'Italian Game',
      examples: [{ game_id: 12, ply: 5, played_at: '2026-12-02T10:00:00Z', result: 'loss', opponent: 'eve' }] },
  ],
  repertoire: { white: 8, black: 5, ok: 10, weak: 1, unchecked: 2, min_times: 3, min_share: 0.6, max_move: 12 },
  puzzles_imported: true,
  mindset: {
    games: 40,
    mistakes: 60,
    labelled: 50,
    min_count: 10,
    labels: [
      { label: 'no_blunder_check', from_games: 20, drill_failures: 2, evidence: 24, share: 0.45, enough: true, puzzle_themes: ['defensiveMove'] },
      { label: 'greedy', from_games: 3, drill_failures: 0, evidence: 3, share: 0.06, enough: false, puzzle_themes: ['sacrifice'] },
    ],
    rule_feedback: [{ label: 'greedy', confirmed: 1, rejected: 1, relabelled: 0, wrong_rate: 0.5 }],
    drills: { count: 4, threat: { ok: 2, total: 4 }, candidates: { ok: 3, total: 4 }, move: { ok: 2, total: 4 }, safety: { ok: 1, total: 2 } },
  },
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
    expect(practice.map((l) => l.getAttribute('href'))).toContain('#/puzzles?themes=fork,middlegame')
    expect(screen.getByText(/4 cards due · 20 cards in total/)).toBeInTheDocument()
    // Repertoire: nước quen dùng, nước engine chọn, đường tới thế cờ và ván ví dụ
    expect(screen.getByText('3. Bc4')).toBeInTheDocument()
    expect(screen.getByText('6 times, 80% of the time')).toBeInTheDocument()
    expect(screen.getByText('3. d4')).toBeInTheDocument()
    expect(screen.getByText('1.e4 e5 2.Nf3 Nc6')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'eve (2026-12-02)' })).toHaveAttribute('href', '#/games/12?ply=5')
    expect(screen.getByText(/45% of your mistakes: No safety check/)).toBeInTheDocument()
    expect(screen.getByText(/Greedy capture \(3\/10\)/)).toBeInTheDocument()
    expect(screen.getByText(/4 thinking drills: saw the threat 2\/4/)).toBeInTheDocument()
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
    await user.click(screen.getByRole('button', { name: 'Keep to study' }))
    expect(pin).toHaveBeenCalledWith(9, 'pinned')
  })

  it('asks for a goal when there is none', async () => {
    vi.spyOn(api, 'improve').mockResolvedValue({ ...DATA, goal: null, weaknesses: null, plan: null, repertoire_weak: [] })
    render(<ImprovePage />)
    expect(await screen.findByText(/No goal yet/)).toBeInTheDocument()
  })
})
