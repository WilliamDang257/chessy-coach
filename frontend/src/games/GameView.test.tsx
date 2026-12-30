import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import { api } from '../api/client'
import { GAME } from '../test/fixtures'
import type { Explanation, Settings } from '../api/types'
import { playLine } from '../lib/game'
import { GameView } from './GameView'

describe('GameView', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
    vi.spyOn(api, 'game').mockResolvedValue(GAME)
    vi.spyOn(api, 'setView').mockResolvedValue({})
    vi.spyOn(api, 'explain').mockRejectedValue(new Error('not needed'))
    vi.spyOn(api, 'digest').mockResolvedValue({
      game_id: 7,
      analysis_status: 'done',
      suggested_questions: [
        { id: 'overview', ply: null, text: 'Why did I lose this game?' },
        { id: 'mistake:6', ply: 6, text: 'Why was Nf6 a mistake?' },
      ],
    })
    vi.spyOn(api, 'notes').mockResolvedValue([
      {
        id: 1,
        created_at: '2026-12-18T10:00:00Z',
        summary: 'Lost to a quick mate',
        lessons: ['Check f7 before moving'],
        review_plies: [6],
        source: 'claude',
      },
    ])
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
      { timeout: 5000 }, // báo sau debounce 300 ms; máy bận thì lâu hơn mặc định 1 s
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

  it('copies the session opener and jumps to a suggested question', async () => {
    const user = userEvent.setup()
    render(<GameView id={7} />)
    await user.click(await screen.findByRole('button', { name: 'Ask about this game' }))
    expect(await navigator.clipboard.readText()).toBe('Q&A session for game #7')
    expect(screen.getByText('Check f7 before moving')).toBeInTheDocument()

    await user.click(await screen.findByRole('button', { name: /Why was Nf6 a mistake\?/ }))
    expect(await navigator.clipboard.readText()).toBe('Why was Nf6 a mistake?')
    expect(
      screen.getByText('Blunder: Nf6 drops your winning chances by 49.9%. Better was Qe7 (-0.3).'),
    ).toBeInTheDocument()
  })

  it('copies the AI chat data pack for the game and for the current move', async () => {
    const pack = vi.spyOn(api, 'chatPack').mockResolvedValue({
      scope: 'game',
      game_id: 7,
      language: 'en',
      depth: 'medium',
      instructions: 'Stockfish data is the truth.',
      game: {
        game_id: 7, platform: 'lichess', played_at: '2026-12-01T10:00:00Z', result: 'loss', termination: 'checkmate',
        color: 'black', time_class: 'rapid', time_control: '600',
        players: { user: { name: 'me', elo: null }, opponent: { name: 'you', elo: null } },
        opening: { eco: null, name: null, left_theory_at_ply: null }, plies: 7, analysis_status: 'done',
      },
      pgn: '1. e4 e5 *',
      moves: [],
    })
    const user = userEvent.setup()
    render(<GameView id={7} />)
    await user.click(await screen.findByRole('button', { name: 'Copy analysis for AI' }))
    expect(pack).toHaveBeenCalledWith(7, 'en', undefined)
    const text = await navigator.clipboard.readText()
    expect(text).toContain('# Game #7 analysis')
    expect(text).toContain('Stockfish data is the truth.')
    expect(await screen.findByText(/Data pack copied \(\d+ characters\)/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /3\.\.\. Nf6 — blunder/ }))
    await user.click(screen.getByRole('button', { name: 'Copy this move for AI (3... Nf6)' }))
    expect(pack).toHaveBeenLastCalledWith(7, 'en', 6)
  })

  it('copies the opener and opens the claude.ai window of the desktop app', async () => {
    const pack = vi.spyOn(api, 'chatPack')
    const openClaude = vi.fn().mockResolvedValue(true)
    window.pywebview = { api: { open_claude: openClaude } }
    try {
      const user = userEvent.setup()
      render(<GameView id={7} />)
      await user.click(await screen.findByRole('button', { name: 'Ask on claude.ai' }))
      expect(openClaude).toHaveBeenCalledOnce()
      expect(await navigator.clipboard.readText()).toBe('Q&A session for game #7')
      expect(pack).not.toHaveBeenCalled()
      expect(await screen.findByText(/claude\.ai chat opened to the right of the board/)).toBeInTheDocument()
    } finally {
      delete window.pywebview
    }
  })

  it('jumps to the move clicked on the win chance chart', async () => {
    render(<GameView id={7} />)
    const chart = await screen.findByRole('slider', { name: /Win chance chart/ })
    expect(chart).toHaveAttribute('aria-valuenow', '0')
    expect(chart.querySelector('.win-dot.dot-blunder')).not.toBeNull()
    vi.spyOn(chart, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 600, 48))
    const total = GAME.moves.length
    fireEvent.click(chart, { clientX: (600 * 6) / total })
    expect(chart).toHaveAttribute('aria-valuenow', '6')
    expect(
      screen.getByText('Blunder: Nf6 drops your winning chances by 49.9%. Better was Qe7 (-0.3).'),
    ).toBeInTheDocument()
  })

  it('resizes the board with the keyboard without changing the move, and saves the size', async () => {
    const save = vi.spyOn(api, 'saveSettings').mockResolvedValue({} as Settings)
    render(<GameView id={7} initialPly={2} />)
    const handle = await screen.findByRole('separator', { name: /resize the board/ })
    fireEvent.keyDown(handle, { key: 'ArrowLeft' })
    expect(save).toHaveBeenCalledWith({ ui_prefs: { board_scale: 0.95 } })
    expect(handle).toHaveAttribute('aria-valuenow', '95')
    expect(screen.getByRole('slider', { name: /Win chance chart/ })).toHaveAttribute('aria-valuenow', '2')
    fireEvent.doubleClick(handle)
    expect(handle).toHaveAttribute('aria-valuenow', '100')
  })

  it('shows a move from the explanation on the board and returns to the game', async () => {
    const explanation: Explanation = {
      game_id: 7,
      ply: 6,
      analyzed: true,
      move: { uci: 'g8f6', san: 'Nf6', number: '3...' },
      by: 'user',
      phase: 'opening',
      class: 'blunder',
      layers: { tactical: { refutation: { san: ['Qxf7#'], motifs: [] } } },
      presentation: { template: 'move_explanation_v1', sections: [3], variant: 'mistake', depth: 'medium' },
    }
    vi.mocked(api.explain).mockResolvedValue(explanation)
    vi.spyOn(api, 'settings').mockResolvedValue({ coach_prefs: { explain_depth: 'medium' } } as unknown as Settings)
    const user = userEvent.setup()
    render(<GameView id={7} initialPly={6} />)
    await user.click(await screen.findByRole('button', { name: 'Qxf7#' }, { timeout: 15000 }))
    const after = playLine(GAME.moves[5].fen, ['Qxf7#'], 0)!
    expect(screen.getByText('Viewing line:').parentElement).toHaveTextContent('Viewing line: Qxf7#')
    await waitFor(() => expect(api.setView).toHaveBeenLastCalledWith(expect.objectContaining({ ply: 6, fen: after.fen })), {
      timeout: 15000,
    })
    await user.click(screen.getByRole('button', { name: 'Back to game' }))
    expect(screen.queryByText('Viewing line:')).not.toBeInTheDocument()
    await waitFor(() => expect(api.setView).toHaveBeenLastCalledWith(expect.objectContaining({ ply: 6, fen: GAME.moves[5].fen })), {
      timeout: 15000,
    })
  })
})
