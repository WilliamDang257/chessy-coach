import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import { api } from '../api/client'
import { GameList } from './GameList'

describe('GameList', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
    window.localStorage.clear()
    vi.spyOn(api, 'games').mockResolvedValue({ total: 0, hidden: 0, items: [] })
  })
  afterEach(() => vi.restoreAllMocks())

  it('shows sync progress while a sync is running', async () => {
    vi.spyOn(api, 'syncStatus').mockResolvedValue({
      platforms: [],
      jobs: {},
      games_pending_analysis: 12,
      progress: [{ platform: 'chesscom', done: 7, total: 84, added: 1234 }],
    })
    render(<GameList />)
    expect(await screen.findByRole('status')).toHaveTextContent('Syncing chesscom: 7/84 months, 1234 games added')
    expect(screen.getByText('12 games waiting for analysis')).toBeInTheDocument()
  })

  it('shows no progress when idle', async () => {
    vi.spyOn(api, 'syncStatus').mockResolvedValue({ platforms: [], jobs: {}, games_pending_analysis: 0, progress: [] })
    render(<GameList />)
    expect(await screen.findByText(/No games yet/)).toBeInTheDocument()
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('hides bullet by default and remembers toggled time controls', async () => {
    vi.spyOn(api, 'syncStatus').mockResolvedValue({ platforms: [], jobs: {}, games_pending_analysis: 0, progress: [] })
    const games = vi.mocked(api.games).mockResolvedValue({ total: 0, hidden: 3, items: [] })
    render(<GameList />)
    expect(await screen.findByText('No games match the selected time controls (3 games hidden).')).toBeInTheDocument()
    expect(games).toHaveBeenLastCalledWith(expect.objectContaining({ excludeTimeClasses: ['ultrabullet', 'bullet'] }))
    const bullet = screen.getByRole('button', { name: 'bullet' })
    expect(bullet).toHaveAttribute('aria-pressed', 'false')

    fireEvent.click(bullet)
    await waitFor(() =>
      expect(games).toHaveBeenLastCalledWith(expect.objectContaining({ excludeTimeClasses: ['ultrabullet'] })),
    )
    expect(bullet).toHaveAttribute('aria-pressed', 'true')
    expect(JSON.parse(window.localStorage.getItem('games.hiddenTimeClasses') ?? '[]')).toEqual(['ultrabullet'])
  })

  it('filters to marked games and toggles a star in the list', async () => {
    vi.spyOn(api, 'syncStatus').mockResolvedValue({ platforms: [], jobs: {}, games_pending_analysis: 0, progress: [] })
    const item = {
      id: 5, platform: 'lichess', platform_game_id: 'a', source: 'sync', played_at: '2026-12-01T10:00:00Z',
      time_class: 'rapid', color: 'white', result: 'win', termination: null, eco: null, opening_name: 'Italian',
      white_name: 'me', black_name: 'opp', user_elo: null, opp_elo: null, counts_for_metrics: true,
      left_theory_ply: null, analysis_status: 'done', mistake_counts: {}, bookmark: null,
    } as const
    const games = vi.mocked(api.games).mockResolvedValue({ total: 1, hidden: 0, items: [{ ...item }] })
    const save = vi.spyOn(api, 'saveBookmark').mockResolvedValue({ note: '', created_at: 'x', updated_at: 'x' })
    render(<GameList />)

    const star = await screen.findByRole('button', { name: 'Mark for review' })
    fireEvent.click(star)
    await waitFor(() => expect(save).toHaveBeenCalledWith(5))
    expect(await screen.findByRole('button', { name: 'Remove mark' })).toHaveAttribute('aria-pressed', 'true')

    fireEvent.click(screen.getByRole('button', { name: /Marked only/ }))
    await waitFor(() => expect(games).toHaveBeenLastCalledWith(expect.objectContaining({ bookmarked: true })))
  })
})
