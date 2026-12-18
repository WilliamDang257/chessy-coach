import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import { api } from '../api/client'
import type { CoachRules } from '../api/types'
import { ClaudeSetup, mcpConfigSnippet } from './ClaudeSetup'

const RULES: CoachRules = {
  rules_version: 2,
  language: 'en',
  project_instructions: '[rules_version: 2]\nYou are a chess coach.',
  mcp_server: { command: 'C:\\ChessCoach\\chesscoach-mcp.exe' },
}

describe('ClaudeSetup', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
    vi.spyOn(api, 'coachRules').mockResolvedValue(RULES)
  })
  afterEach(() => vi.restoreAllMocks())

  it('builds the claude_desktop_config entry', () => {
    expect(JSON.parse(mcpConfigSnippet(RULES))).toEqual({
      mcpServers: { 'chess-coach': { command: 'C:\\ChessCoach\\chesscoach-mcp.exe' } },
    })
  })

  it('copies the Project instructions and shows the rules version', async () => {
    const user = userEvent.setup()
    render(<ClaudeSetup language="en" />)
    expect(await screen.findByText('Rules version: 2')).toBeInTheDocument()
    expect(api.coachRules).toHaveBeenCalledWith('en')
    await user.click(screen.getByRole('button', { name: 'Copy Project instructions' }))
    expect(await navigator.clipboard.readText()).toBe(RULES.project_instructions)
    expect(screen.getByText('Copied to clipboard')).toBeInTheDocument()
  })
})
