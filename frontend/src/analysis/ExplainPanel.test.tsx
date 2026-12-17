import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import { api } from '../api/client'
import type { Explanation } from '../api/types'
import { ExplainPanel } from './ExplainPanel'

const BASE: Explanation = {
  game_id: 7,
  ply: 6,
  is_user_move: true,
  analyzed: true,
  class: 'blunder',
  wp_drop: 49.9,
  move: { uci: 'g8f6', san: 'Nf6' },
  best: { uci: 'g7g6', san: 'g6' },
  layers: {
    direct: [],
    tactical: [{ type: 'refutation_line', pv_san: ['Qxf7#'], pv_uci: ['h5f7'], motifs: ['mate', 'mateIn1'] }],
    positional: [{ type: 'mobility_up', side: 'own', before: 20, after: 26 }],
    plan: { error: 'not_implemented' },
  },
  presentation: { order: ['direct', 'tactical', 'positional', 'plan'], depth: 'medium', ask_before_diagnosis: true },
}

describe('ExplainPanel', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
  })
  afterEach(() => vi.restoreAllMocks())

  it('shows non-empty layers and skips empty ones', async () => {
    vi.spyOn(api, 'explain').mockResolvedValue(BASE)
    render(<ExplainPanel gameId={7} ply={6} />)
    expect(await screen.findByText('The opponent punishes with: Qxf7# (mate in 1)')).toBeInTheDocument()
    expect(screen.getByText('Mobility of You: 20 → 26 moves.')).toBeInTheDocument()
    expect(screen.queryByText('Direct')).not.toBeInTheDocument()
    expect(api.explain).toHaveBeenCalledWith(7, 6, 'medium')
  })

  it('changes depth', async () => {
    const spy = vi.spyOn(api, 'explain').mockResolvedValue(BASE)
    const user = userEvent.setup()
    render(<ExplainPanel gameId={7} ply={6} />)
    await screen.findByText(/punishes/)
    await user.click(screen.getByRole('button', { name: 'Deep' }))
    await waitFor(() => expect(spy).toHaveBeenLastCalledWith(7, 6, 'deep'))
  })

  it('says when there is nothing to show', async () => {
    vi.spyOn(api, 'explain').mockResolvedValue({ ...BASE, analyzed: false, layers: { direct: [], tactical: [] } })
    render(<ExplainPanel gameId={7} ply={1} />)
    expect(await screen.findByText(/not been analysed by Stockfish/)).toBeInTheDocument()
    expect(screen.getByText('Nothing notable at these layers.')).toBeInTheDocument()
  })
})
