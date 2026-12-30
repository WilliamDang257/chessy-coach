import { defaultPieces } from 'react-chessboard'
import { uciSquares } from '../lib/game'

const FILES = [0, 1, 2, 3, 4, 5, 6, 7]

/** Mũi tên trên bàn nhỏ: `tone` lấy màu đánh giá nước đi (nước yếu / nước tốt). */
export interface MiniArrow {
  uci: string
  tone: 'bad' | 'good'
}

/** Tâm ô cờ trong hệ tọa độ 8×8 của bàn nhìn từ phía `orientation`. */
function center(square: string, orientation: 'white' | 'black'): [number, number] {
  const file = square.charCodeAt(0) - 97
  const rank = Number(square[1]) - 1
  return orientation === 'white' ? [file + 0.5, 7.5 - rank] : [7.5 - file, rank + 0.5]
}

function Arrow({ arrow, orientation }: { arrow: MiniArrow; orientation: 'white' | 'black' }) {
  const { from, to } = uciSquares(arrow.uci)
  const [x1, y1] = center(from, orientation)
  const [x2, y2] = center(to, orientation)
  const angle = Math.atan2(y2 - y1, x2 - x1)
  const tip = (turn: number, back: number) => [x2 - back * Math.cos(angle + turn), y2 - back * Math.sin(angle + turn)].join(',')
  return (
    <g className={`mini-arrow-${arrow.tone}`}>
      <line x1={x1} y1={y1} x2={x2 - 0.35 * Math.cos(angle)} y2={y2 - 0.35 * Math.sin(angle)} />
      <polygon points={`${x2},${y2} ${tip(0.5, 0.62)} ${tip(-0.5, 0.62)}`} />
    </g>
  )
}

/** Bàn cờ thu nhỏ trên thẻ: chỉ vẽ, không tương tác (nhẹ hơn nhiều so với Chessboard). */
export function MiniBoard({ fen, orientation, arrows = [] }: { fen: string; orientation: 'white' | 'black'; arrows?: MiniArrow[] }) {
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
      {arrows.length > 0 && (
        <svg className="mini-arrows" viewBox="0 0 8 8">
          {arrows.map((a) => <Arrow key={`${a.tone}${a.uci}`} arrow={a} orientation={orientation} />)}
        </svg>
      )}
    </div>
  )
}
