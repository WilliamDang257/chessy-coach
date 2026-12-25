import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import { api } from '../api/client'
import type { UpdateInfo, UpdateStatus } from '../api/types'
import { AboutSection, UpdateBanner } from './Updates'

const BASE: UpdateInfo = {
  current: '0.1.0',
  latest: '0.2.0',
  available: true,
  page_url: 'https://github.com/o/r/releases/tag/v0.2.0',
  notes: 'Bug fixes',
  asset_name: 'ChessCoach-Setup-0.2.0.exe',
  error: null,
  can_install: true,
  repo_url: 'https://github.com/o/r',
}

const STATUS: UpdateStatus = { downloaded: 0, total: null, last_update: null }

describe('Updates', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
    vi.spyOn(api, 'updateStatus').mockResolvedValue(STATUS)
  })
  afterEach(() => vi.restoreAllMocks())

  it('banner installs the new version', async () => {
    vi.spyOn(api, 'updates').mockResolvedValue(BASE)
    const install = vi.spyOn(api, 'installUpdate').mockResolvedValue({ started: true, version: '0.2.0' })
    const user = userEvent.setup()
    render(<UpdateBanner />)
    expect(await screen.findByText(/ChessCoach 0.2.0 is available \(you have 0.1.0\)/)).toBeInTheDocument()
    await user.click(screen.getByText('Update now'))
    expect(install).toHaveBeenCalled()
    expect(await screen.findByText(/will close and reopen/)).toBeInTheDocument()
  })

  it('banner offers a download link when the app cannot install itself, and hides on Later', async () => {
    vi.spyOn(api, 'updates').mockResolvedValue({ ...BASE, can_install: false })
    const user = userEvent.setup()
    render(<UpdateBanner />)
    expect(await screen.findByRole('link', { name: 'Download' })).toHaveAttribute('href', BASE.page_url)
    await user.click(screen.getByText('Later'))
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('shows download progress while installing', async () => {
    vi.spyOn(api, 'updates').mockResolvedValue(BASE)
    vi.spyOn(api, 'updateStatus').mockResolvedValue({ ...STATUS, downloaded: 42, total: 100 })
    vi.spyOn(api, 'installUpdate').mockReturnValue(new Promise(() => {}))
    const user = userEvent.setup()
    render(<UpdateBanner />)
    await user.click(await screen.findByText('Update now'))
    expect(await screen.findByText(/42%/, {}, { timeout: 3000 })).toBeDisabled()
  })

  it.each([
    [true, /was updated to 0.2.0/],
    [false, /update to ChessCoach 0.2.0 did not finish/],
  ])('reports the previous update after reopening (ok=%s)', async (ok, text) => {
    vi.spyOn(api, 'updates').mockResolvedValue({ ...BASE, available: false })
    vi.spyOn(api, 'updateStatus').mockResolvedValue({ ...STATUS, last_update: { version: '0.2.0', ok } })
    const user = userEvent.setup()
    render(<UpdateBanner />)
    expect(await screen.findByText(text)).toBeInTheDocument()
    await user.click(screen.getByText('Dismiss'))
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('banner stays hidden when up to date', async () => {
    const spy = vi.spyOn(api, 'updates').mockResolvedValue({ ...BASE, latest: '0.1.0', available: false })
    render(<UpdateBanner />)
    await vi.waitFor(() => expect(spy).toHaveBeenCalled())
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('about shows version, license notice and links to the tagged source', async () => {
    const spy = vi.spyOn(api, 'updates').mockResolvedValue({ ...BASE, latest: '0.1.0', available: false })
    const user = userEvent.setup()
    render(<AboutSection />)
    expect(await screen.findByText('ChessCoach 0.1.0')).toBeInTheDocument()
    expect(screen.getByText('You have the latest version.')).toBeInTheDocument()
    expect(screen.getByText(/ABSOLUTELY NO WARRANTY/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Source code' })).toHaveAttribute('href', 'https://github.com/o/r/tree/v0.1.0')
    expect(screen.getByRole('link', { name: 'GPL v3 license' })).toHaveAttribute('href', 'https://github.com/o/r/blob/main/LICENSE')
    await user.click(screen.getByText('Check for updates'))
    expect(spy).toHaveBeenLastCalledWith(true)
  })
})
