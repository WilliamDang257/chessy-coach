import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import { api } from '../api/client'
import type { GameBookmark } from '../api/types'
import { BookmarkControl } from './BookmarkControl'

const MARK: GameBookmark = { note: '', created_at: '2026-12-22T10:00:00Z', updated_at: '2026-12-22T10:00:00Z' }

function Harness({ initial }: { initial: GameBookmark | null }) {
  const [b, setB] = useState(initial)
  return <BookmarkControl gameId={7} bookmark={b} onChange={setB} />
}

describe('BookmarkControl', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
  })
  afterEach(() => vi.restoreAllMocks())

  it('marks a game, saves a note and unmarks it', async () => {
    const save = vi
      .spyOn(api, 'saveBookmark')
      .mockResolvedValueOnce(MARK)
      .mockResolvedValueOnce({ ...MARK, note: 'endgame' })
    const del = vi.spyOn(api, 'deleteBookmark').mockResolvedValue({ deleted: true })
    render(<Harness initial={null} />)

    fireEvent.click(screen.getByRole('button', { name: /Mark for review/ }))
    const input = await screen.findByRole('textbox', { name: 'Mark note' })
    expect(save).toHaveBeenLastCalledWith(7, '')
    expect(screen.getByRole('button', { name: /Marked/ })).toHaveAttribute('aria-pressed', 'true')

    fireEvent.change(input, { target: { value: 'endgame' } })
    fireEvent.blur(input)
    await waitFor(() => expect(save).toHaveBeenLastCalledWith(7, 'endgame'))

    fireEvent.click(screen.getByRole('button', { name: /Marked/ }))
    await waitFor(() => expect(del).toHaveBeenCalledWith(7))
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
  })

  it('does not save when the note is unchanged', async () => {
    const save = vi.spyOn(api, 'saveBookmark')
    render(<Harness initial={{ ...MARK, note: 'x' }} />)
    fireEvent.blur(screen.getByRole('textbox', { name: 'Mark note' }))
    expect(save).not.toHaveBeenCalled()
  })
})
