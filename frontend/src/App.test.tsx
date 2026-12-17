import { describe, expect, it } from 'vitest'
import { parseRoute } from './App'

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
