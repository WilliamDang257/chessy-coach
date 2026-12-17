import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import { api } from '../api/client'
import { GAME } from '../test/fixtures'
import { GameView } from './GameView'

describe('GameView', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
    vi.spyOn(api, 'game').mockResolvedValue(GAME)
    vi.spyOn(api, 'setView').mockResolvedValue({})
    vi.spyOn(api, 'explain').mockRejectedValue(new Error('not needed'))
  })
  afterEach(() => vi.restoreAllMocks())

  it('shows the template comment at a mistake and enters retry mode', async () => {
    const user = userEvent.setup()
    render(<GameView id={7} />)
    expect(await screen.findByText(/King's Pawn Game/)).toBeInTheDocument()
    expect(screen.getByText(/Left theory at move 2\./)).toBeInTheDocument()
    expect(
      screen.getByText(/You may have not asked “what does my opponent want\?” after their last move\./),
    ).toBeInTheDocument()
    expect(screen.getByText('(not sure)')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /3\.\.\. Nf6 — blunder/ }))
    expect(
      screen.getByText('Blunder: Nf6 drops your winning chances by 49.9%. Better was Qe7 (-0.3).'),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(screen.getByText(/What would you play here/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Show answer' }))
    expect(screen.getByText('Qe7')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Leave retry mode' }))
    expect(screen.queryByText(/What would you play here/)).not.toBeInTheDocument()
  })

  it('reports the viewed position to the backend', async () => {
    render(<GameView id={7} />)
    await waitFor(() =>
      expect(api.setView).toHaveBeenCalledWith({ kind: 'game', ref_id: '7', ply: 0, fen: GAME.start_fen }),
    )
  })

  it('queues an unanalysed game when it is opened', async () => {
    vi.mocked(api.game).mockResolvedValue({ ...GAME, analysis_status: 'none', analysis: [], mistakes: [] })
    const reanalyze = vi.spyOn(api, 'reanalyze').mockResolvedValue({ queued: true })
    render(<GameView id={7} />)
    expect(await screen.findByText('Queuing this game for analysis…')).toBeInTheDocument()
    await waitFor(() => expect(reanalyze).toHaveBeenCalledWith(7))
  })

  it('does not requeue an analysed game', async () => {
    const reanalyze = vi.spyOn(api, 'reanalyze').mockResolvedValue({ queued: true })
    render(<GameView id={7} />)
    await screen.findByText(/King's Pawn Game/)
    expect(reanalyze).not.toHaveBeenCalled()
  })
})
