import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api } from '../api/client'
import type { ChatEvent, ChatMessage, ChatSettings, GameChat } from '../api/types'
import i18n from '../i18n'
import { Markdown } from '../lib/Markdown'
import { ChatPanel } from './ChatPanel'

const USAGE = { month: '2026-12', calls: 1, cost_usd: 0.0123 }
const SETTINGS: ChatSettings = {
  mode: 'in_app',
  provider: 'anthropic',
  model: 'claude-haiku-5-5',
  monthly_limit_usd: 5,
  has_key: { anthropic: true, openai: false, gemini: false },
  usage: { month: '2026-12', calls: 0, cost_usd: 0 },
  models: [{ provider: 'anthropic', id: 'claude-haiku-5-5', label: 'Claude Haiku 5.5', input: 0.1, output: 0.5 }],
}
const msg = (id: number, role: ChatMessage['role'], content: string, verified: boolean | null = null): ChatMessage => ({
  id,
  role,
  content,
  tools: [],
  verified,
  model: null,
  ts: '2026-12-25T10:00:00Z',
})
const EMPTY: GameChat = { sessions: [], running: null }

function show(settings = SETTINGS) {
  const onJump = vi.fn()
  render(
    <ChatPanel
      gameId={7}
      analyzed
      ply={6}
      settings={settings}
      questions={[{ id: 'mistake:8', ply: 8, text: 'Why was Nf6 a mistake?' }]}
      onJump={onJump}
      onAnswered={() => {}}
    />,
  )
  return onJump
}

describe('ChatPanel', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
    vi.spyOn(api, 'chatPrompts').mockResolvedValue([
      { name: 'analyse_game', title: 'Analyse game', text: 'Session for #{game_id}.', arguments: [] },
    ])
  })
  afterEach(() => vi.restoreAllMocks())

  it('sends a suggested question, shows progress, then the checked answer', async () => {
    const chat = vi.spyOn(api, 'gameChat').mockResolvedValue(EMPTY)
    let finish = () => {}
    const ask = vi.spyOn(api, 'askChat').mockImplementation(async (_id, _body, onEvent) => {
      onEvent({ type: 'started', session_id: 's1' })
      onEvent({ type: 'tool', name: 'explain_move' })
      await new Promise<void>((r) => (finish = r))
      const done: ChatEvent = {
        type: 'done', session_id: 's1', text: 'x', verified: false, unverified_items: ['Bb4'], usage: USAGE,
      }
      onEvent(done)
    })
    const onJump = show()
    await userEvent.click(await screen.findByRole('button', { name: /Why was Nf6/ }))
    expect(onJump).toHaveBeenCalledWith(8)
    expect(ask.mock.calls[0].slice(0, 2)).toEqual([7, { text: 'Why was Nf6 a mistake?', session_id: undefined, ply: 8 }])
    expect(screen.getByRole('status')).toHaveTextContent('Getting data: explain_move')

    chat.mockResolvedValue({
      sessions: [{ id: 's1', messages: [msg(1, 'user', 'Why?'), msg(2, 'assistant', '**Nf6** drops f7', false)] }],
      running: null,
    })
    finish()
    expect(await screen.findByText('Nf6')).toBeInTheDocument()
    expect(screen.getByText(/Not verified/)).toHaveTextContent('Does not match: Bb4')
    expect(screen.getByText(/This month: 0.012 \/ 5 USD/)).toBeInTheDocument()
  })

  it('keeps the question when the provider fails', async () => {
    vi.spyOn(api, 'gameChat').mockResolvedValue(EMPTY)
    vi.spyOn(api, 'askChat').mockImplementation(async (_i, _b, onEvent) =>
      onEvent({ type: 'error', code: 'llm_auth', message: 'raw' }),
    )
    show()
    const box = screen.getByRole('textbox')
    await userEvent.type(box, 'What now?{Enter}')
    expect(await screen.findByText(/API key is wrong/)).toBeInTheDocument()
    expect(box).toHaveValue('What now?')
  })

  it('fills the game id into a template and reports a refused request', async () => {
    vi.spyOn(api, 'gameChat').mockResolvedValue(EMPTY)
    const ask = vi.spyOn(api, 'askChat').mockRejectedValue(new ApiError('llm_budget_exceeded', 'raw', 409))
    show()
    await userEvent.click(await screen.findByRole('button', { name: 'Analyse game' }))
    expect(ask.mock.calls[0][1].text).toBe('Session for #7.')
    expect(await screen.findByText(/monthly spending limit is reached/)).toBeInTheDocument()
  })

  it('picks up a question that is still running', async () => {
    vi.spyOn(api, 'gameChat').mockResolvedValue({ sessions: [], running: { session_id: 's9', question: 'Earlier one' } })
    show()
    expect(await screen.findByText('Earlier one')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled()
  })

  it('needs an API key', async () => {
    vi.spyOn(api, 'gameChat').mockResolvedValue(EMPTY)
    show({ ...SETTINGS, has_key: { ...SETTINGS.has_key, anthropic: false } })
    expect(screen.getByText(/No API key yet/)).toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('button', { name: /Why was Nf6/ })).toBeDisabled())
  })
})

describe('Markdown', () => {
  it('renders lists and bold but never HTML', () => {
    const { container } = render(<Markdown text={'Hi **you**\n\n- one\n- two\n\n1. first\n2. second\n<img src=x>'} />)
    expect(container.querySelector('strong')).toHaveTextContent('you')
    expect(container.querySelectorAll('ul li')).toHaveLength(2)
    expect(container.querySelectorAll('ol li')).toHaveLength(2)
    expect(container.querySelector('img')).toBeNull()
  })

  it('does not turn a move number into a list', () => {
    const { container } = render(<Markdown text={'12. Nd4 is best'} />)
    expect(container.querySelector('ol')).toBeNull()
    expect(container).toHaveTextContent('12. Nd4 is best')
  })
})
