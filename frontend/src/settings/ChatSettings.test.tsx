import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ApiError, api } from '../api/client'
import type { ChatSettings } from '../api/types'
import i18n from '../i18n'
import { ChatSettingsSection } from './ChatSettings'

const BASE: ChatSettings = {
  mode: 'desktop',
  provider: 'openai',
  model: 'gpt-6.1-terra',
  monthly_limit_usd: 5,
  has_key: { anthropic: false, openai: false, gemini: false },
  usage: { month: '2026-12', calls: 3, cost_usd: 0.5 },
  models: [
    { provider: 'openai', id: 'gpt-6.1-terra', label: 'GPT-6.1 Terra', input: 1, output: 5 },
    { provider: 'gemini', id: 'gemini-3.1-flash-lite', label: 'Gemini', input: 0.25, output: 1.5 },
  ],
}

beforeEach(async () => {
  await i18n.changeLanguage('en')
})
afterEach(() => vi.restoreAllMocks())

it('shows the key and limit only for in-app chat, saves and tests the key', async () => {
  const inApp = { ...BASE, mode: 'in_app' as const }
  vi.spyOn(api, 'chatSettings').mockResolvedValue(BASE)
  vi.spyOn(api, 'saveChatSettings').mockResolvedValue(inApp)
  const saveKey = vi.spyOn(api, 'saveChatKey').mockResolvedValue({ ...inApp, has_key: { ...BASE.has_key, openai: true } })
  vi.spyOn(api, 'checkChatKey').mockRejectedValue(new ApiError('llm_auth', 'raw', 400))
  render(<ChatSettingsSection />)
  await screen.findByText('AI questions')
  expect(screen.queryByLabelText(/API key/, { selector: 'input[type=password]' })).toBeNull()

  await userEvent.click(await screen.findByRole('radio', { name: /Chat inside the app/ }))
  expect(await screen.findByText(/0.500 USD, 3 model calls/)).toBeInTheDocument()
  expect(screen.queryByText(/^Gemini \(/)).toBeNull() // chỉ model của hãng đang chọn
  await userEvent.type(screen.getByLabelText(/^API key/), 'sk-1')
  await userEvent.click(screen.getAllByRole('button', { name: 'Save' })[0])
  expect(saveKey).toHaveBeenCalledWith('openai', 'sk-1')
  await userEvent.click(await screen.findByRole('button', { name: 'Test key' }))
  expect(await screen.findByText(/API key is wrong/)).toBeInTheDocument()
})
