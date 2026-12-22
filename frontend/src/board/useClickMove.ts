import { Chess, type Square } from 'chess.js'
import { useMemo, useState, type CSSProperties } from 'react'

type Drop = (args: { sourceSquare: string; targetSquare: string | null }) => boolean

const DOT: CSSProperties = { background: 'radial-gradient(circle, var(--sq-hint) 22%, transparent 24%)' }
const RING: CSSProperties = { background: 'radial-gradient(circle, transparent 62%, var(--sq-hint) 64%)' }
const SELECTED: CSSProperties = { background: 'var(--sq-selected)' }

function legalTargets(fen: string, square: string): { to: string; capture: boolean }[] {
  try {
    const chess = new Chess(fen)
    return chess.moves({ square: square as Square, verbose: true }).map((m) => ({ to: m.to, capture: m.isCapture() || m.isEnPassant() }))
  } catch {
    return []
  }
}

/**
 * Đi quân bằng cách bấm: bấm quân của bên đang đi để chọn (hiện chấm các ô đi hợp lệ),
 * bấm ô đích để đi qua cùng hàm `onDrop` dùng cho kéo-thả. Khi kéo quân cũng hiện chấm.
 * Chỉ dùng luật chess.js để liệt kê nước hợp lệ; việc chấm đúng/sai vẫn do `onDrop` quyết định.
 */
export function useClickMove(fen: string, enabled: boolean, onDrop: Drop) {
  const [selected, setSelected] = useState<{ fen: string; square: string } | null>(null)
  // Lựa chọn chỉ còn hiệu lực ở đúng thế cờ đã chọn (đổi thế/tắt thì tự bỏ, không cần effect).
  const active = enabled && selected?.fen === fen ? selected.square : null
  const targets = useMemo(() => (active ? legalTargets(fen, active) : []), [fen, active])

  const turn = fen.split(' ')[1] === 'b' ? 'b' : 'w'
  const ownPiece = (piece: { pieceType: string } | null) => piece !== null && piece.pieceType[0] === turn

  const onSquareClick = ({ piece, square }: { piece: { pieceType: string } | null; square: string }) => {
    if (!enabled) return
    if (active && targets.some((t) => t.to === square)) {
      setSelected(null)
      onDrop({ sourceSquare: active, targetSquare: square })
      return
    }
    setSelected(ownPiece(piece) && active !== square ? { fen, square } : null)
  }
  const onPieceDrag = ({ piece, square }: { piece: { pieceType: string }; square: string | null }) => {
    if (enabled && square && ownPiece(piece)) setSelected({ fen, square })
  }
  const wrappedDrop: Drop = (args) => {
    setSelected(null)
    return onDrop(args)
  }

  const squareStyles: Record<string, CSSProperties> = {}
  if (active) {
    squareStyles[active] = SELECTED
    for (const t of targets) squareStyles[t.to] = t.capture ? RING : DOT
  }
  return { onSquareClick, onPieceDrag, onPieceDrop: wrappedDrop, squareStyles }
}
