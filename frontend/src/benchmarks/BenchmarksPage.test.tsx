import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import { api } from '../api/client'
import type { BenchmarkTable, BenchmarkTimeClass, Goal } from '../api/types'
import { BenchmarksPage } from './BenchmarksPage'

function table(tc: BenchmarkTimeClass): BenchmarkTable {
  const empty = tc === 'classical'
  return {
    status: 'ok',
    time_class: tc,
    band_min: tc === 'blitz' ? 1500 : 800,
    table: { installed: true, built_at: '2026-12-23T03:00:00Z', source: 'live', sample_source: 'lichess-db-2026-11', engine_version: 'Stockfish 17', depth: 16 },
    time_classes: ['blitz', 'rapid'],
    bands: empty ? [] : [{ band: '1900-2000', games: 91 }, { band: '2000-2100', games: 300 }],
    metrics: empty
      ? []
      : [
          { metric: 'blunders_per_game', phase: 'all', dir: -1, values: { '1900-2000': { p25: 0.9, median: 1.25, p75: 1.6 }, '2000-2100': { p25: 0.8, median: 1.1, p75: 1.4 } } },
          { metric: 'missed_tactic_rate', phase: 'endgame', dir: -1, values: { '2000-2100': { p25: 0.1, median: 0.2, p75: 0.3 } } },
        ],
  }
}

const GOAL = { goal_id: 1, time_class: 'blitz', target_band: '1900-2000' } as Goal

describe('BenchmarksPage', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
    vi.spyOn(api, 'goals').mockResolvedValue([GOAL])
    vi.spyOn(api, 'benchmarkStatus').mockResolvedValue({ table: { installed: true }, analysis: null })
    vi.spyOn(api, 'benchmarks').mockImplementation((tc) => Promise.resolve(table(tc)))
  })
  afterEach(() => vi.restoreAllMocks())

  it('shows medians and P25–P75 per band, highlighting the goal band', async () => {
    render(<BenchmarksPage />)
    const grid = await screen.findByRole('table')
    expect(api.benchmarks).toHaveBeenCalledWith('blitz')
    expect(screen.getByText(/Latest table from the benchmark builder/)).toBeInTheDocument()
    expect(within(grid).getByText('91 games')).toBeInTheDocument()
    const row = within(grid).getByRole('row', { name: /^Blunders per game/ })
    expect(within(row).getByText('1.25')).toBeInTheDocument()
    expect(within(row).getByText('0.90–1.60')).toBeInTheDocument()
    expect(within(grid).getByRole('columnheader', { name: /1900-2000/ })).toHaveClass('goal-band')
    expect(within(grid).getByText('—')).toBeInTheDocument() // dải chưa có số cho chỉ số này
    expect(screen.getByText(/Blitz is only sampled from 1500/)).toBeInTheDocument()
  })

  it('switches time control and says when there is no data', async () => {
    const user = userEvent.setup()
    render(<BenchmarksPage />)
    await screen.findByRole('table')
    await user.selectOptions(screen.getByRole('combobox'), 'classical')
    expect(await screen.findByText(/No classical data yet/i)).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })
})
