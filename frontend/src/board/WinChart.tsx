import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Score } from '../api/types'
import { winProbability } from '../lib/evaluation'

/** Một điểm trên biểu đồ: `white` = điểm theo góc nhìn Trắng sau nước `ply` (null = chưa có phân tích). */
export type WinPoint = { ply: number; label: string; white: Score | null; badge: string | null }

const W = 1000
const H = 100

/**
 * Biểu đồ xác suất thắng theo nước (góc nhìn Trắng; lật theo hướng bàn cờ như thanh đánh giá).
 * Bấm vào biểu đồ để nhảy tới nước tương ứng. `points[0]` là thế ban đầu (ply 0).
 */
export function WinChart({
  points,
  ply,
  orientation,
  disabled,
  onSelect,
}: {
  points: WinPoint[]
  ply: number
  orientation: 'white' | 'black'
  disabled?: boolean
  onSelect: (ply: number) => void
}) {
  const { t } = useTranslation()
  const ref = useRef<HTMLDivElement>(null)
  const [hover, setHover] = useState<number | null>(null)
  const total = points.length - 1
  if (total < 1) return null

  // Ply chưa phân tích: giữ giá trị gần nhất trước đó.
  const wp: number[] = []
  points.forEach((p, i) => wp.push(p.white ? winProbability(p.white) : i === 0 ? 50 : wp[i - 1]))
  const flipped = orientation === 'black'
  const x = (i: number) => (i / total) * W
  const y = (v: number) => (flipped ? (v / 100) * H : H - (v / 100) * H)
  const line = wp.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ')
  const baseline = flipped ? 0 : H
  const area = `M0,${baseline} L${line.replace(/ /g, ' L')} L${W},${baseline} Z`

  const plyAt = (clientX: number) => {
    const rect = ref.current?.getBoundingClientRect()
    if (!rect || rect.width === 0) return 0
    const ratio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width))
    return Math.round(ratio * total)
  }

  const shown = hover
  const tip = shown !== null ? points[shown] : null
  const tipWhite = shown !== null ? Math.round(wp[shown]) : 0
  const tipPct = shown !== null ? (shown / total) * 100 : 0

  return (
    <div
      className={`win-chart ${disabled ? 'disabled' : ''}`}
      ref={ref}
      role="slider"
      aria-label={t('game.winChart')}
      aria-valuemin={0}
      aria-valuemax={total}
      aria-valuenow={ply}
      aria-valuetext={points[ply]?.label}
      aria-disabled={disabled || undefined}
      onMouseMove={(e) => setHover(plyAt(e.clientX))}
      onMouseLeave={() => setHover(null)}
      onClick={(e) => !disabled && onSelect(plyAt(e.clientX))}
    >
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
        <path d={area} className="win-area" />
        <line x1={0} x2={W} y1={H / 2} y2={H / 2} className="win-mid" />
        {shown !== null && <line x1={x(shown)} x2={x(shown)} y1={0} y2={H} className="win-hover" />}
        <line x1={x(ply)} x2={x(ply)} y1={0} y2={H} className="win-current" />
      </svg>
      {points.map((p, i) =>
        p.badge ? (
          <span
            key={p.ply}
            className={`win-dot dot-${p.badge}`}
            style={{ left: `${(i / total) * 100}%`, top: `${(y(wp[i]) / H) * 100}%` }}
          />
        ) : null,
      )}
      {tip && (
        <div className="win-tip" style={{ left: `${tipPct}%`, transform: `translateX(-${tipPct}%)` }}>
          {tip.label} · {t('game.winWhite', { pct: tipWhite })}
          {tip.badge && <> · {t(`class.${tip.badge}`)}</>}
        </div>
      )}
    </div>
  )
}
