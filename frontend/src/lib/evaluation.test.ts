import { describe, expect, it } from 'vitest'
import { flip, formatScore, toWhite, winProbability } from './evaluation'

describe('evaluation', () => {
  it('maps scores to win probability', () => {
    expect(winProbability({ cp: 0, mate: null })).toBeCloseTo(50)
    expect(winProbability({ cp: 300, mate: null })).toBeGreaterThan(75)
    expect(winProbability({ cp: null, mate: 2 })).toBe(100)
    expect(winProbability({ cp: null, mate: -1 })).toBe(0)
  })

  it('flips to the white perspective for black users', () => {
    expect(flip({ cp: 50, mate: null })).toEqual({ cp: -50, mate: null })
    expect(toWhite({ cp: null, mate: 3 }, 'black')).toEqual({ cp: null, mate: -3 })
    expect(toWhite({ cp: 20, mate: null }, 'white')).toEqual({ cp: 20, mate: null })
  })

  it('formats scores like a chess GUI', () => {
    expect(formatScore({ cp: 120, mate: null })).toBe('+1.2')
    expect(formatScore({ cp: -45, mate: null })).toBe('-0.5')
    expect(formatScore({ cp: null, mate: -2 })).toBe('#-2')
  })
})
