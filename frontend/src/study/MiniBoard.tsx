import { defaultPieces } from 'react-chessboard'

const FILES = [0, 1, 2, 3, 4, 5, 6, 7]

/** Bàn cờ thu nhỏ để trang trí thẻ bài học: chỉ vẽ, không tương tác (nhẹ hơn nhiều so với Chessboard). */
export function MiniBoard({ fen, orientation }: { fen: string; orientation: 'white' | 'black' }) {
  const rows = fen
    .split(' ')[0]
    .split('/')
    .map((row) => row.replace(/\d/g, (n) => ' '.repeat(Number(n))))
  const order = orientation === 'white' ? FILES : [...FILES].reverse()
  return (
    <div className="mini-board" aria-hidden="true">
      {order.flatMap((r) =>
        order.map((f) => {
          const c = rows[r]?.[f] ?? ' '
          const Piece = c === ' ' ? null : defaultPieces[`${c === c.toUpperCase() ? 'w' : 'b'}${c.toUpperCase()}`]
          return <span key={`${r}${f}`} className={(r + f) % 2 ? 'dark' : ''}>{Piece && <Piece />}</span>
        }),
      )}
    </div>
  )
}
