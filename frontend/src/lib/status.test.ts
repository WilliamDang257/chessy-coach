import { describe, expect, it } from 'vitest'
import i18n from '../i18n'
import type { GameSummary } from '../api/types'
import { GAME } from '../test/fixtures'
import { analysisStatusText } from './status'

const t = i18n.getFixedT('en')

function game(over: Partial<GameSummary>): GameSummary {
  return { ...GAME, ...over }
}

describe('analysisStatusText', () => {
  it('shows per-position progress while running', () => {
    const g = game({ analysis_status: 'running', analysis_progress: { stage: 'positions', done: 30, total: 64 } })
    expect(analysisStatusText(t, g)).toBe('Analysing 30/64 positions')
  })

  it('shows the mistake stage', () => {
    const g = game({ analysis_status: 'running', analysis_progress: { stage: 'mistakes', done: 1, total: 3 } })
    expect(analysisStatusText(t, g)).toBe('Checking mistakes 1/3')
  })

  it('falls back to the plain status', () => {
    expect(analysisStatusText(t, game({ analysis_status: 'running' }))).toBe('Running')
    expect(analysisStatusText(t, game({ analysis_status: 'done' }))).toBe('Done')
  })
})
