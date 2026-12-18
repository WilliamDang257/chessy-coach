import { describe, expect, it } from 'vitest'
import type { Puzzle } from '../api/types'
import { applyReply, playMove, startProgress } from './puzzle'

// Trắng: Qxf7+ Kh8, Qf8# (giả định đơn giản để thử luồng hai nước).
const PUZZLE: Puzzle = {
  id: 't1',
  fen: '6k1/5p1p/8/8/8/r7/5Q1P/6K1 b - - 0 1',
  start_fen: '6k1/5p1p/8/8/8/8/r4Q1P/6K1 w - - 1 2',
  opponent_move: { uci: 'a3a2', san: 'Ra2' },
  solution: ['f2f7', 'g8h8', 'f7f8'],
  solution_san: ['Qxf7+', 'Kh8', 'Qf8#'],
  to_move: 'white',
  rating: 1500,
  popularity: 90,
  nb_plays: 1000,
  themes: ['mateIn2'],
  opening_tags: [],
}

describe('puzzle moves', () => {
  it('plays the solution with an automatic reply', () => {
    const first = playMove(PUZZLE, startProgress(PUZZLE), 'f2', 'f7')
    expect(first.outcome).toBe('correct')
    expect(first.reply).toBe('g8h8')
    const afterReply = applyReply(first.progress, first.reply!)
    expect(afterReply.step).toBe(2)
    const last = playMove(PUZZLE, afterReply, 'f7', 'f8')
    expect(last.outcome).toBe('solved')
    expect(last.progress.status).toBe('solved')
  })

  it('fails on a wrong move and ignores illegal ones', () => {
    expect(playMove(PUZZLE, startProgress(PUZZLE), 'f2', 'e5').outcome).toBe('illegal')
    const wrong = playMove(PUZZLE, startProgress(PUZZLE), 'f2', 'f3')
    expect(wrong.outcome).toBe('wrong')
    expect(wrong.progress.status).toBe('failed')
  })
})
