import { Chess } from 'chess.js'
import type { CommentTemplate, GameDetail, MoveAnalysis } from '../api/types'

/** FEN sau `ply` nửa nước (0 = thế ban đầu). */
export function fenAt(game: Pick<GameDetail, 'start_fen' | 'moves'>, ply: number): string {
  return ply <= 0 ? game.start_fen : game.moves[Math.min(ply, game.moves.length) - 1].fen
}

/** Nhãn số nước: ply 1 → "1.", ply 2 → "1...". */
export function moveNumberLabel(ply: number): string {
  const n = Math.ceil(ply / 2)
  return ply % 2 === 1 ? `${n}.` : `${n}...`
}

/** Chuỗi SAN từ đầu ván có số thứ tự nước: "1.e4 e5 2.Nf3". */
export function numberedLine(line: string[]): string {
  return line.map((san, i) => (i % 2 === 0 ? `${i / 2 + 1}.${san}` : san)).join(' ')
}

/** Tham số cho template nhận xét: làm tròn wp_drop, giữ nguyên phần còn lại. */
export function commentParams(comment: CommentTemplate): Record<string, string | number> {
  const params = { ...comment.params }
  if (typeof params.wp_drop === 'number') params.wp_drop = params.wp_drop.toFixed(1)
  return params
}

export type RetryOutcome =
  | { kind: 'illegal' }
  | { kind: 'correct'; san: string; uci: string; fen: string }
  | { kind: 'wrong'; san: string; uci: string; fen: string }

/**
 * Chấm một nước thử lại tại thế cờ `fen`. Chỉ nước tốt nhất của Stockfish (đã lưu trong phân tích)
 * được tính là đúng; frontend không tự đánh giá thế cờ.
 */
export function checkRetryMove(fen: string, from: string, to: string, analysis: MoveAnalysis): RetryOutcome {
  const chess = new Chess(fen)
  let move
  try {
    move = chess.move({ from, to, promotion: 'q' })
  } catch {
    return { kind: 'illegal' }
  }
  const uci = move.from + move.to + (move.promotion ?? '')
  const fenAfter = chess.fen()
  return uci === analysis.best_uci
    ? { kind: 'correct', san: move.san, uci, fen: fenAfter }
    : { kind: 'wrong', san: move.san, uci, fen: fenAfter }
}

/** Mũi tên cho một nước dạng UCI. */
export function uciSquares(uci: string): { from: string; to: string } {
  return { from: uci.slice(0, 2), to: uci.slice(2, 4) }
}

/**
 * Đi `san[0..index]` từ thế `fen` (để xem một biến của phần giải thích trên bàn cờ).
 * Trả null nếu biến không hợp lệ tại thế đó.
 */
export function playLine(fen: string, san: string[], index: number): { fen: string; uci: string } | null {
  const chess = new Chess(fen)
  let uci = ''
  try {
    for (const m of san.slice(0, index + 1)) {
      const move = chess.move(m)
      uci = move.from + move.to + (move.promotion ?? '')
    }
  } catch {
    return null
  }
  return uci ? { fen: chess.fen(), uci } : null
}
