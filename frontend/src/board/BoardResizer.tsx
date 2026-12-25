import { useRef, type KeyboardEvent, type PointerEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { MIN_BOARD_SCALE, clampBoardScale } from '../lib/uiPrefs'

const KEY_STEP = 0.05

/**
 * Vạch giữa bàn cờ và cột bên: kéo (hoặc phím ←/→) để đổi cỡ bàn, bấm đúp để về cỡ tự động.
 * `scale` = tỉ lệ so với cỡ lớn nhất vừa màn hình; phần tử liền trước là cột bàn cờ.
 */
export function BoardResizer({ scale, onChange, onCommit }: {
  scale: number
  onChange: (scale: number) => void
  onCommit: (scale: number) => void
}) {
  const { t } = useTranslation()
  const drag = useRef<{ x: number; width: number; fit: number; scale: number } | null>(null)

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    const width = e.currentTarget.previousElementSibling?.getBoundingClientRect().width ?? 0
    if (width === 0) return
    e.preventDefault()
    e.currentTarget.setPointerCapture(e.pointerId)
    drag.current = { x: e.clientX, width, fit: width / scale, scale }
  }
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current
    if (!d) return
    d.scale = clampBoardScale((d.width + e.clientX - d.x) / d.fit)
    onChange(d.scale)
  }
  const onPointerEnd = () => {
    const d = drag.current
    drag.current = null
    if (d) onCommit(d.scale)
  }
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
    e.preventDefault()
    e.stopPropagation() // ←/→ ở nơi khác là chuyển nước
    onCommit(clampBoardScale(scale + (e.key === 'ArrowRight' ? KEY_STEP : -KEY_STEP)))
  }

  return (
    <div
      className="board-resizer"
      role="separator"
      tabIndex={0}
      aria-orientation="vertical"
      aria-label={t('game.resizeBoard')}
      title={t('game.resizeBoard')}
      aria-valuemin={MIN_BOARD_SCALE * 100}
      aria-valuemax={100}
      aria-valuenow={Math.round(scale * 100)}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerEnd}
      onPointerCancel={onPointerEnd}
      onDoubleClick={() => onCommit(1)}
      onKeyDown={onKeyDown}
    />
  )
}
