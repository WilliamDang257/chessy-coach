import type { Color, Score } from '../api/types'

// Hệ số của công thức xác suất thắng (Lichess). Chỉ dùng để vẽ thanh đánh giá; mọi phân loại
// nước và chỉ số đều do backend tính theo cấu hình.
const WP_K = 0.00368208

/** Xác suất thắng 0..100 từ góc nhìn của bên có điểm `score`. */
export function winProbability(score: Score): number {
  if (score.mate !== null) return score.mate > 0 ? 100 : 0
  const cp = score.cp ?? 0
  return 50 + 50 * (2 / (1 + Math.exp(-WP_K * cp)) - 1)
}

export function flip(score: Score): Score {
  return {
    cp: score.cp === null ? null : -score.cp,
    mate: score.mate === null ? null : -score.mate,
  }
}

/** Đổi điểm từ góc nhìn người dùng sang góc nhìn Trắng. */
export function toWhite(score: Score, userColor: Color): Score {
  return userColor === 'white' ? score : flip(score)
}

/** Hiển thị kiểu bàn cờ: +1.2, -0.4, #3, #-2. `mate = 0` nghĩa là đã bị chiếu hết. */
export function formatScore(score: Score): string {
  if (score.mate !== null) return `#${score.mate}`
  const cp = score.cp ?? 0
  const pawns = cp / 100
  return `${pawns >= 0 ? '+' : ''}${pawns.toFixed(1)}`
}
