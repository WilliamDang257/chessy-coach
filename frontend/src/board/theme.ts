import type { CSSProperties } from 'react'

/** Màu ô cờ và khung bàn dùng chung cho mọi bàn cờ (màu lấy từ biến CSS trong index.css). */
export const BOARD_THEME: {
  boardStyle: CSSProperties
  lightSquareStyle: CSSProperties
  darkSquareStyle: CSSProperties
} = {
  boardStyle: { borderRadius: '6px', overflow: 'hidden', boxShadow: '0 4px 18px rgba(0, 0, 0, 0.35)' },
  lightSquareStyle: { backgroundColor: 'var(--board-light)' },
  darkSquareStyle: { backgroundColor: 'var(--board-dark)' },
}
