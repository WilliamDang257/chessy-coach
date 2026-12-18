import { Chess } from 'chess.js'
import type { Puzzle } from '../api/types'

/** Trạng thái giải: ``step`` = chỉ số nước tiếp theo của người giải trong ``puzzle.solution`` (0, 2, 4…). */
export interface PuzzleProgress {
  fen: string
  step: number
  status: 'playing' | 'solved' | 'failed'
  lastMove: string | null
}

export type PuzzleOutcome = 'illegal' | 'correct' | 'wrong' | 'solved'

export function startProgress(puzzle: Puzzle): PuzzleProgress {
  return { fen: puzzle.start_fen, step: 0, status: 'playing', lastMove: puzzle.opponent_move.uci }
}

export function applyUci(fen: string, uci: string): string {
  const chess = new Chess(fen)
  chess.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] })
  return chess.fen()
}

/**
 * Nước của người giải (sai thì thế cờ giữ nguyên). Đúng nếu trùng lời giải, hoặc chiếu hết (Lichess chấp nhận mọi nước chiếu hết).
 * Phong cấp: dùng quân trong lời giải nếu cùng ô đi/đến, không thì hậu. Đúng mà còn nước: trả kèm ``reply``
 * (nước của đối phương, UI tự đi sau một nhịp bằng ``applyReply``).
 */
export function playMove(
  puzzle: Pick<Puzzle, 'solution'>,
  progress: PuzzleProgress,
  from: string,
  to: string,
): { outcome: PuzzleOutcome; progress: PuzzleProgress; reply: string | null } {
  const expected = puzzle.solution[progress.step] ?? ''
  const promotion = expected.startsWith(from + to) && expected.length === 5 ? expected[4] : 'q'
  const chess = new Chess(progress.fen)
  let move
  try {
    move = chess.move({ from, to, promotion })
  } catch {
    return { outcome: 'illegal', progress, reply: null }
  }
  const uci = move.from + move.to + (move.promotion ?? '')
  const fen = chess.fen()
  if (uci !== expected && !chess.isCheckmate()) {
    // Sai: giữ thế cờ trước nước sai để hiện lời giải đúng chỗ.
    return { outcome: 'wrong', progress: { ...progress, status: 'failed' }, reply: null }
  }
  const next = progress.step + 1
  if (next >= puzzle.solution.length || chess.isCheckmate()) {
    return { outcome: 'solved', progress: { fen, step: next, status: 'solved', lastMove: uci }, reply: null }
  }
  return { outcome: 'correct', progress: { ...progress, fen, step: next, lastMove: uci }, reply: puzzle.solution[next] }
}

export function applyReply(progress: PuzzleProgress, reply: string): PuzzleProgress {
  return { ...progress, fen: applyUci(progress.fen, reply), step: progress.step + 1, lastMove: reply }
}
