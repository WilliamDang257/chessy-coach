import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import i18n from '../i18n'
import en from '../i18n/en.json'
import viJson from '../i18n/vi.json'
import { TIP_SECTIONS } from './sections'
import { TipsPage, fold } from './TipsPage'

const PARAMS = { metric_depth: 16, display_depth: 20, mobility_delta: 5, blunder: 20, inaccuracy: 5, mistake: 10 }

describe('TipsPage', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
    vi.spyOn(api, 'tipsParams').mockResolvedValue(PARAMS)
  })
  afterEach(() => vi.restoreAllMocks())

  it('explains terms with the configured numbers', async () => {
    render(<TipsPage />)
    expect(await screen.findByText('Depth')).toBeInTheDocument()
    expect(screen.getByText(/Metrics use depth 16 for every move; mistakes are re-analysed at depth 20/)).toBeInTheDocument()
    expect(screen.getByText(/Loses 20% win probability or more/)).toBeInTheDocument()
  })

  it('filters terms by search text', async () => {
    const user = userEvent.setup()
    render(<TipsPage />)
    await screen.findByText('Depth')
    await user.type(screen.getByRole('searchbox'), 'mobility')
    expect(screen.getByText('Mobility')).toBeInTheDocument()
    expect(screen.queryByText('Depth')).not.toBeInTheDocument()
    await user.clear(screen.getByRole('searchbox'))
    await user.type(screen.getByRole('searchbox'), 'zzzz')
    expect(screen.getByText('No matching terms.')).toBeInTheDocument()
  })

  it('has a name and description for every term in both languages', () => {
    for (const lang of [en, viJson]) {
      for (const s of TIP_SECTIONS) {
        expect(lang.tips.sections).toHaveProperty(s.id)
        for (const id of s.terms) {
          const term = (lang.tips.terms as Record<string, { name: string; desc: string }>)[id]
          expect(term?.name, `${id}`).toBeTruthy()
          expect(term?.desc, `${id}`).toBeTruthy()
        }
      }
    }
  })

  it('folds Vietnamese diacritics for search', () => {
    expect(fold('Độ linh hoạt')).toBe('do linh hoat')
  })
})
