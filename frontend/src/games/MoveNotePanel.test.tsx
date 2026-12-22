import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import type { MoveNote } from '../api/types'
import i18n from '../i18n'
import { MoveNotePanel } from './MoveNotePanel'

const NOTE: MoveNote = { ply: 12, intent: 'attack', confidence: 'sure', text: 'Go for the king', updated_at: '2026-12-19T10:00:00' }

describe('MoveNotePanel', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
  })
  afterEach(() => vi.restoreAllMocks())

  it('opens collapsed and saves intent, confidence and text', async () => {
    const saved = { ...NOTE, text: 'Kingside push' }
    const spy = vi.spyOn(api, 'saveMoveNote').mockResolvedValue(saved)
    const onSaved = vi.fn()
    render(<MoveNotePanel gameId={3} ply={12} note={undefined} onSaved={onSaved} />)
    await userEvent.click(screen.getByRole('button', { name: /Add a note/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Attack' }))
    await userEvent.click(screen.getByRole('button', { name: 'Sure' }))
    await userEvent.type(screen.getByLabelText('Your thoughts on this move'), 'Kingside push')
    await userEvent.click(screen.getByRole('button', { name: 'Save note' }))
    expect(spy).toHaveBeenCalledWith(3, 12, { intent: 'attack', confidence: 'sure', text: 'Kingside push' })
    expect(onSaved).toHaveBeenCalledWith(saved)
  })

  it('deletes the note when everything is cleared', async () => {
    const spy = vi.spyOn(api, 'deleteMoveNote').mockResolvedValue({ deleted: true })
    const onSaved = vi.fn()
    render(<MoveNotePanel gameId={3} ply={12} note={NOTE} onSaved={onSaved} />)
    expect(screen.getByRole('button', { name: 'Attack' })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(screen.getByRole('button', { name: 'Attack' }))
    await userEvent.click(screen.getByRole('button', { name: 'Sure' }))
    await userEvent.clear(screen.getByLabelText('Your thoughts on this move'))
    await userEvent.click(screen.getByRole('button', { name: 'Delete note' }))
    expect(spy).toHaveBeenCalledWith(3, 12)
    expect(onSaved).toHaveBeenCalledWith(null)
  })
})
