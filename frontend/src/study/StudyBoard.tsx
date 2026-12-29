import { Chess } from 'chess.js'
import { useState, type CSSProperties } from 'react'
import { useTranslation } from 'react-i18next'
import { Chessboard } from 'react-chessboard'
import { BOARD_THEME } from '../board/theme'
import { useClickMove } from '../board/useClickMove'
import { uciSquares } from '../lib/game'

const PIECES = ['q', 'r', 'b', 'n'] as const

/** Các nước hợp lệ (UCI) từ ô đi tới ô đến; nhiều hơn một khi phong cấp. */
export function legalMoves(fen: string, from: string, to: string): string[] {
  try {
    return new Chess(fen)
      .moves({ verbose: true })
      .filter((m) => m.from === from && m.to === to)
      .map((m) => `${m.from}${m.to}${m.promotion ?? ''}`)
  } catch {
    return []
  }
}

/** Bàn cờ của Study: kéo hoặc bấm để đi, phong cấp thì hỏi quân (tàn cuộc có thể cần quân khác hậu). */
export function StudyBoard({
  fen,
  orientation,
  lastMove = null,
  onMove,
}: {
  fen: string
  orientation: 'white' | 'black'
  lastMove?: string | null
  onMove?: (uci: string) => void
}) {
  const { t } = useTranslation()
  const [pending, setPending] = useState<{ fen: string; from: string; to: string } | null>(null)
  const promotion = pending?.fen === fen ? pending : null

  const onPieceDrop = ({ sourceSquare, targetSquare }: { sourceSquare: string; targetSquare: string | null }) => {
    if (!onMove || !targetSquare) return false
    const moves = legalMoves(fen, sourceSquare, targetSquare)
    if (moves.length === 0) return false
    if (moves.length > 1) {
      setPending({ fen, from: sourceSquare, to: targetSquare })
      return false
    }
    onMove(moves[0])
    return true
  }
  const click = useClickMove(fen, onMove !== undefined, onPieceDrop)

  const squareStyles: Record<string, CSSProperties> = {}
  if (lastMove) {
    const { from, to } = uciSquares(lastMove)
    squareStyles[from] = squareStyles[to] = { background: 'var(--sq-last-move)' }
  }
  Object.assign(squareStyles, click.squareStyles)

  return (
    <div className="board-col">
      <div className="board">
        <Chessboard
          options={{
            ...BOARD_THEME,
            id: 'study',
            position: fen,
            boardOrientation: orientation,
            squareStyles,
            allowDragging: onMove !== undefined,
            onPieceDrop: click.onPieceDrop,
            onSquareClick: click.onSquareClick,
            onPieceDrag: click.onPieceDrag,
          }}
        />
      </div>
      {promotion && (
        <p className="study-promote" role="group" aria-label={t('study.promote')}>
          {t('study.promote')}{' '}
          {PIECES.map((p) => (
            <button
              key={p}
              className="sm"
              onClick={() => {
                setPending(null)
                onMove?.(`${promotion.from}${promotion.to}${p}`)
              }}
            >
              {t(`study.piece.${p}`)}
            </button>
          ))}
        </p>
      )}
    </div>
  )
}
