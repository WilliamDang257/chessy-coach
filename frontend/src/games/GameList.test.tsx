import { render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import { api } from '../api/client'
import { GameList } from './GameList'

describe('GameList', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
    vi.spyOn(api, 'games').mockResolvedValue({ total: 0, items: [] })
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
})
