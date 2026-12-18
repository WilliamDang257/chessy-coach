import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import { api } from '../api/client'
import type { BenchmarkStatus as Status } from '../api/types'
import { BenchmarkStatus } from './BenchmarkStatus'

const RUNNING: Status = {
  table: { installed: false },
  analysis: {
    state: 'running',
    started_at: '2026-12-18T01:00:00Z',
    updated_at: '2026-12-18T10:00:00Z',
    workers: 7,
    per_band: 100,
    run: { done: 393, total: 1392, seconds_per_game: 52.4, eta_s: 73_800 },
    done: 400,
    target: 1400,
    bands: [
      { time_class: 'rapid', band: '800-900', done: 30, pending: 70, failed: 0, target: 100 },
      { time_class: 'rapid', band: '900-1000', done: 29, pending: 71, failed: 2, target: 100 },
    ],
  },
}

describe('BenchmarkStatus', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
  })
  afterEach(() => vi.restoreAllMocks())

  it('shows analysis progress, rate, ETA and per-band counts', async () => {
    vi.spyOn(api, 'benchmarkStatus').mockResolvedValue(RUNNING)
    const user = userEvent.setup()
    render(<BenchmarkStatus />)
    expect(await screen.findByText(/400\/1400 sample games analysed \(29%\)/)).toBeInTheDocument()
    expect(screen.getByText('Analysing')).toBeInTheDocument()
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '29')
    expect(screen.getByText(/about 52 s per game \(7 engines in parallel\)/)).toBeInTheDocument()
    expect(screen.getByText(/about 20.5 h left/)).toBeInTheDocument()
    expect(screen.getByText(/No benchmark table installed yet/)).toBeInTheDocument()
    await user.click(screen.getByText('By rating band'))
    expect(screen.getByText('29/100')).toBeInTheDocument()
    expect(screen.getByText('· 2 failed')).toBeInTheDocument()
  })

  it('says when nothing has run', async () => {
    vi.spyOn(api, 'benchmarkStatus').mockResolvedValue({ table: { installed: true, built_at: null, groups: 28 }, analysis: null })
    render(<BenchmarkStatus />)
    expect(await screen.findByText('No benchmark analysis has run on this machine.')).toBeInTheDocument()
    expect(screen.getByText(/28 groups/)).toBeInTheDocument()
  })
})
