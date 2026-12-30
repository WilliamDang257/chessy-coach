import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import type { Mistake } from '../api/types'
import i18n from '../i18n'
import { MindsetFeedback } from './MindsetFeedback'

const MISTAKE: Mistake = {
  id: 5,
  ply: 6,
  kind: 'blunder',
  phase: 'opening',
  motif: null,
  mindset: 'no_blunder_check',
  mindset_confidence: 'high',
  comment: { template: 'x', params: {} },
}

describe('MindsetFeedback', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
  })
  afterEach(() => vi.restoreAllMocks())

  it('confirms or relabels with a note', async () => {
    const send = vi.spyOn(api, 'mindsetFeedback')
      .mockResolvedValueOnce({ id: 5, mindset: 'no_blunder_check', mindset_feedback: 'confirm', mindset_user_label: null, mindset_user_note: null })
      .mockResolvedValueOnce({ id: 5, mindset: 'no_blunder_check', mindset_feedback: 'relabel', mindset_user_label: 'rushed', mindset_user_note: 'saw it' })
    const user = userEvent.setup()
    render(<MindsetFeedback mistake={MISTAKE} />)
    await user.click(screen.getByRole('button', { name: 'Correct' }))
    expect(send).toHaveBeenLastCalledWith(5, { verdict: 'confirm', label: null, note: null })
    expect(await screen.findByText('You confirmed this label.')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Not right, I actually thought…' }))
    await user.selectOptions(screen.getByRole('combobox'), 'rushed')
    await user.type(screen.getByLabelText(/Note/), 'saw it')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(send).toHaveBeenLastCalledWith(5, { verdict: 'relabel', label: 'rushed', note: 'saw it' })
    expect(await screen.findByText('You changed it to: Rushing a critical position.')).toBeInTheDocument()
  })

  it('rejects when no other label fits', async () => {
    const send = vi.spyOn(api, 'mindsetFeedback').mockResolvedValue({ id: 5, mindset: 'no_blunder_check', mindset_feedback: 'reject', mindset_user_label: null, mindset_user_note: null })
    const user = userEvent.setup()
    render(<MindsetFeedback mistake={MISTAKE} />)
    await user.click(screen.getByRole('button', { name: 'Not right, I actually thought…' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(send).toHaveBeenCalledWith(5, { verdict: 'reject', label: null, note: null })
    expect(await screen.findByText('You rejected this label.')).toBeInTheDocument()
  })
})
