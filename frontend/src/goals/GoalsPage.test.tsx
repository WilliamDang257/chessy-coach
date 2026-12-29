import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import type { GapAnalysis, Goal } from '../api/types'
import i18n from '../i18n'
import { formatMetric } from '../lib/metrics'
import { GoalsPage } from './GoalsPage'

const GOAL: Goal = {
  goal_id: 1,
  target_elo: 1800,
  platform: 'chesscom',
  time_class: 'rapid',
  deadline: '2027-06-01',
  minutes_per_week: 300,
  baseline_at: '2026-12-17T00:00:00Z',
  status: 'active',
  created_at: '2026-12-17T00:00:00Z',
  current_elo: 1720,
  target_lichess_elo: 1960,
  target_band: '1900-2000',
}

const GAP: GapAnalysis = {
  goal_id: 1,
  band: '1900-2000',
  target_elo: 1800,
  target_lichess_elo: 1960,
  sample_games: 4,
  window: { from: '2026-11-01T10:00:00Z', to: '2026-12-10T10:00:00Z' },
  metrics: [
    { metric: 'blunders_per_game', phase: 'all', value: 1.5, low: 1.1, high: 2.0, sample_games: 4, dir: -1,
      band_median: 0.8, band_p25: 0.5, band_p75: 1.1, band_games: 300, gap: 1.17, priority: 1.4 },
    { metric: 'conversion_rate', phase: 'all', value: 0.9, low: null, high: null, sample_games: 4, dir: 1,
      band_median: 0.7, band_p25: 0.6, band_p75: 0.8, band_games: 300, gap: 0, priority: 0 },
  ],
  top_weaknesses: [{ metric: 'blunders_per_game', phase: 'all', priority: 1.4, focus_topics: ['fork'] }],
  insufficient_data: [{ reason: 'few_games', have: 4, need: 10 }],
}

describe('GoalsPage', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
  })
  afterEach(() => vi.restoreAllMocks())

  it('creates a goal from the form', async () => {
    vi.spyOn(api, 'goals').mockResolvedValue([])
    const create = vi.spyOn(api, 'createGoal').mockResolvedValue(GOAL)
    vi.spyOn(api, 'goalGap').mockResolvedValue(GAP)
    const user = userEvent.setup()
    render(<GoalsPage />)
    const elo = await screen.findByLabelText('Target rating')
    await user.clear(elo)
    await user.type(elo, '1800')
    await user.click(screen.getByRole('button', { name: 'Set goal' }))
    expect(create).toHaveBeenCalledWith(expect.objectContaining({ target_elo: 1800, platform: 'chesscom', time_class: 'rapid' }))
    expect(await screen.findByText(/Goal: 1800 rapid on Chess.com/)).toBeInTheDocument()
  })

  it('shows the gap against the target band', async () => {
    vi.spyOn(api, 'goals').mockResolvedValue([GOAL])
    vi.spyOn(api, 'goalGap').mockResolvedValue(GAP)
    render(<GoalsPage />)
    expect(await screen.findByText(/Only 4 analysed games; at least 10/)).toBeInTheDocument()
    expect(screen.getAllByText('Blunders per game')).toHaveLength(2)
    expect(screen.getByText(/practice: fork/)).toBeInTheDocument()
    expect(screen.getByText('1.2')).toBeInTheDocument()
    expect(screen.getByText('at level')).toBeInTheDocument()
    expect(screen.getByText('90%')).toBeInTheDocument()
  })

  it('says when a metric has too few samples instead of showing a gap', async () => {
    vi.spyOn(api, 'goals').mockResolvedValue([GOAL])
    const metric = { ...GAP.metrics[0], metric: 'missed_tactic_rate', gap: undefined, priority: undefined,
      insufficient_samples: { have: 1, need: 10 } }
    vi.spyOn(api, 'goalGap').mockResolvedValue({ ...GAP, metrics: [metric], top_weaknesses: [] })
    render(<GoalsPage />)
    expect(await screen.findByText('not enough data (1/10 chances)')).toBeInTheDocument()
  })
})

describe('formatMetric', () => {
  it('formats by unit', () => {
    expect(formatMetric('missed_tactic_rate', 0.234)).toBe('23%')
    expect(formatMetric('wp_end_of_opening', 52.4)).toBe('52%')
    expect(formatMetric('blunders_per_game', 1.234)).toBe('1.23')
    expect(formatMetric('theory_depth', 8)).toBe('8.0')
    expect(formatMetric('avg_wp_drop', null)).toBe('—')
  })
})
