import { afterEach, describe, expect, it, vi } from 'vitest'
import { CLAUDE_URL, openClaude } from './desktop'

describe('openClaude', () => {
  afterEach(() => {
    delete window.pywebview
    vi.restoreAllMocks()
  })

  it('uses the desktop window when the app provides one', async () => {
    const open = vi.fn().mockResolvedValue(true)
    window.pywebview = { api: { open_claude: open } }
    const tab = vi.spyOn(window, 'open').mockReturnValue(null)
    expect(await openClaude()).toBe('window')
    expect(open).toHaveBeenCalledOnce()
    expect(tab).not.toHaveBeenCalled()
  })

  it('falls back to a browser tab', async () => {
    window.pywebview = { api: { open_claude: vi.fn().mockResolvedValue(false) } }
    const tab = vi.spyOn(window, 'open').mockReturnValue(null)
    expect(await openClaude()).toBe('browser')
    expect(tab).toHaveBeenCalledWith(CLAUDE_URL, '_blank', 'noopener')
  })

  it('opens a tab outside the desktop app', async () => {
    const tab = vi.spyOn(window, 'open').mockReturnValue(null)
    expect(await openClaude()).toBe('browser')
    expect(tab).toHaveBeenCalledOnce()
  })
})
