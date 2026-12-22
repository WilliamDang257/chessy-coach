import { describe, expect, it } from 'vitest'
import { GAME } from '../test/fixtures'
import { checkRetryMove, commentParams, fenAt, moveNumberLabel } from './game'

describe('game helpers', () => {
  it('finds the position after a ply', () => {
    expect(fenAt(GAME, 0)).toBe(GAME.start_fen)
    expect(fenAt(GAME, 2)).toBe(GAME.moves[1].fen)
    expect(fenAt(GAME, 99)).toBe(GAME.moves[5].fen)
  })

  it('labels move numbers', () => {
    expect(moveNumberLabel(1)).toBe('1.')
    expect(moveNumberLabel(6)).toBe('3...')
  })

  it('rounds wp_drop for comments', () => {
    expect(commentParams(GAME.mistakes[0].comment).wp_drop).toBe('49.9')
  })

  it('grades retry moves against the stored best move', () => {
    const before = fenAt(GAME, 5)
    const a = GAME.analysis[0]
    expect(checkRetryMove(before, 'd8', 'e7', a)).toMatchObject({ kind: 'correct', san: 'Qe7', uci: 'd8e7' })
    expect(checkRetryMove(before, 'g8', 'f6', a)).toMatchObject({ kind: 'wrong', san: 'Nf6' })
    expect(checkRetryMove(before, 'e8', 'e6', a)).toEqual({ kind: 'illegal' })
  })
})
