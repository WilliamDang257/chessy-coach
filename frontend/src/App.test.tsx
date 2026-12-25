import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App, { parseRoute } from './App'
import { api } from './api/client'
import type { Settings } from './api/types'
import i18n from './i18n'
import { DEFAULT_UI_PREFS, applyUiPrefs } from './lib/uiPrefs'

describe('sidebar', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    applyUiPrefs(DEFAULT_UI_PREFS)
    window.location.hash = ''
  })

  it('collapses, keeps link names and saves the choice', async () => {
    await i18n.changeLanguage('en')
    window.location.hash = '#/tips'
    const never = () => new Promise<never>(() => {})
    vi.spyOn(api, 'health').mockImplementation(never)
    vi.spyOn(api, 'settings').mockImplementation(never)
    vi.spyOn(api, 'updates').mockImplementation(never)
    vi.spyOn(api, 'updateStatus').mockImplementation(never)
    const save = vi.spyOn(api, 'saveSettings').mockResolvedValue({} as Settings)
    render(<App />)
    await userEvent.setup().click(screen.getByRole('button', { name: 'Collapse menu' }))
    expect(save).toHaveBeenCalledWith({ ui_prefs: { sidebar_collapsed: true } })
    expect(screen.getByRole('button', { name: 'Expand menu' })).toHaveAttribute('aria-expanded', 'false')
    expect(screen.getByTitle(i18n.t('nav.puzzles'))).toBeInTheDocument()
  })
})

describe('parseRoute', () => {
  it('parses hash routes', () => {
    expect(parseRoute('#/games/12')).toEqual({ page: 'game', id: 12 })
    expect(parseRoute('#/settings')).toEqual({ page: 'settings' })
    expect(parseRoute('#/tips')).toEqual({ page: 'tips' })
    expect(parseRoute('#/goals')).toEqual({ page: 'goals' })
    expect(parseRoute('')).toEqual({ page: 'games' })
    expect(parseRoute('#/games/abc')).toEqual({ page: 'games' })
  })
})
