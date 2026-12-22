import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { MoveClass, MoveQuality, ProfilePhase } from '../api/types'

// --- Biểu đồ đường (Elo, xu hướng chỉ số) -------------------------------------------------------------------

export interface Series {
  name: string
  color: string
  points: { x: number; y: number }[] // x: thời điểm (ms)
}

const W = 640
const H = 220
const PAD = { left: 44, right: 16, top: 12, bottom: 26 }

function niceTicks(min: number, max: number, count = 4): number[] {
  if (min === max) return [min]
  const step = Math.pow(10, Math.floor(Math.log10((max - min) / count)))
  const err = (max - min) / count / step
  const nice = step * (err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1)
  const out: number[] = []
  for (let v = Math.ceil(min / nice) * nice; v <= max + 1e-9; v += nice) out.push(Number(v.toFixed(6)))
  return out
}

function geometry(series: Series[]) {
  const all = series.flatMap((s) => s.points)
  if (all.length === 0) return null
  const xs = all.map((p) => p.x)
  const ys = all.map((p) => p.y)
  let [y0, y1] = [Math.min(...ys), Math.max(...ys)]
  const padY = (y1 - y0) * 0.08 || Math.abs(y0) * 0.05 || 1
  y0 -= padY
  y1 += padY
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)]
  const sx = (x: number) => PAD.left + (x1 === x0 ? 0.5 : (x - x0) / (x1 - x0)) * (W - PAD.left - PAD.right)
  const sy = (y: number) => PAD.top + (1 - (y - y0) / (y1 - y0)) * (H - PAD.top - PAD.bottom)

  return { x0, x1, sx, sy, ticks: niceTicks(y0, y1) }
}

const dateLabel = (ms: number) => new Date(ms).toISOString().slice(0, 10)

/**
 * Biểu đồ đường SVG: đường 2px, lưới mờ, một trục y. Rê chuột: đường dóng + điểm + tooltip giá trị của mọi
 * đường tại thời điểm gần nhất. Hai đường trở lên mới có chú thích.
 */
export function LineChart({ series, format, label }: { series: Series[]; format: (v: number) => string; label: string }) {
  const [hover, setHover] = useState<number | null>(null)
  const geo = geometry(series)
  if (!geo) return null

  const nearest = (s: Series, x: number) =>
    s.points.reduce((best, p) => (Math.abs(p.x - x) < Math.abs(best.x - x) ? p : best), s.points[0])
  const onMove = (e: React.MouseEvent<SVGRectElement>) => {
    const rect = e.currentTarget.getBoundingClientRect()
    const px = PAD.left + ((e.clientX - rect.left) / rect.width) * (W - PAD.left - PAD.right)
    const t = geo.x0 + ((px - PAD.left) / (W - PAD.left - PAD.right)) * (geo.x1 - geo.x0)
    setHover(t)
  }
  const hovered = hover === null ? [] : series.filter((s) => s.points.length).map((s) => ({ s, p: nearest(s, hover) }))
  const hx = hovered.length ? geo.sx(hovered[0].p.x) : null

  return (
    <figure className="chart">
      {series.length > 1 && (
        <figcaption className="legend">
          {series.map((s) => (
            <span key={s.name}>
              <i style={{ background: s.color }} /> {s.name}
            </span>
          ))}
        </figcaption>
      )}
      <div className="chart-plot">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label}>
          {geo.ticks.map((v) => (
            <g key={v}>
              <line className="grid" x1={PAD.left} x2={W - PAD.right} y1={geo.sy(v)} y2={geo.sy(v)} />
              <text className="axis" x={PAD.left - 6} y={geo.sy(v) + 4} textAnchor="end">
                {format(v)}
              </text>
            </g>
          ))}
          <text className="axis" x={PAD.left} y={H - 6}>
            {dateLabel(geo.x0)}
          </text>
          <text className="axis" x={W - PAD.right} y={H - 6} textAnchor="end">
            {dateLabel(geo.x1)}
          </text>
          {series.map((s) => (
            <polyline
              key={s.name}
              fill="none"
              stroke={s.color}
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
              points={s.points.map((p) => `${geo.sx(p.x)},${geo.sy(p.y)}`).join(' ')}
            />
          ))}
          {hx !== null && <line className="crosshair" x1={hx} x2={hx} y1={PAD.top} y2={H - PAD.bottom} />}
          {hovered.map(({ s, p }) => (
            <circle key={s.name} cx={geo.sx(p.x)} cy={geo.sy(p.y)} r={4.5} fill={s.color} stroke="var(--surface)" strokeWidth={2} />
          ))}
          <rect
            x={PAD.left}
            y={PAD.top}
            width={W - PAD.left - PAD.right}
            height={H - PAD.top - PAD.bottom}
            fill="transparent"
            onMouseMove={onMove}
            onMouseLeave={() => setHover(null)}
          />
        </svg>
        {hx !== null && hovered.length > 0 && (
          <div className="tooltip" style={{ left: `${(hx / W) * 100}%` }}>
            <strong>{dateLabel(hovered[0].p.x)}</strong>
            {hovered.map(({ s, p }) => (
              <div key={s.name}>
                <i style={{ background: s.color }} /> {series.length > 1 ? `${s.name}: ` : ''}
                {format(p.y)}
              </div>
            ))}
          </div>
        )}
      </div>
    </figure>
  )
}

// --- Chất lượng nước đi (thanh 100% xếp chồng theo giai đoạn) -----------------------------------------------

export const CLASSES: MoveClass[] = ['best', 'good', 'inaccuracy', 'mistake', 'blunder']
const PHASES: ProfilePhase[] = ['all', 'opening', 'middlegame', 'endgame']
/** Nhãn % trong đoạn chỉ hiện khi đoạn đủ rộng; đoạn hẹp đọc qua tooltip hoặc bảng. */
const MIN_LABEL_SHARE = 0.08

export function QualityBars({ quality }: { quality: Record<ProfilePhase, MoveQuality | null> }) {
  const { t } = useTranslation()
  const [tip, setTip] = useState<{ phase: ProfilePhase; cls: MoveClass } | null>(null)
  const pct = (n: number, d: number) => `${Math.round((n / d) * 100)}%`
  return (
    <figure className="chart quality">
      <figcaption className="legend">
        {CLASSES.map((c) => (
          <span key={c}>
            <i className={`q-${c}`} /> {t(`profile.class.${c}`)}
          </span>
        ))}
      </figcaption>
      {PHASES.map((phase) => {
        const q = quality[phase]
        return (
          <div className="quality-row" key={phase}>
            <span className="quality-phase">{t(`profile.phase.${phase}`)}</span>
            {q ? (
              <div className="quality-bar" onMouseLeave={() => setTip(null)}>
                {CLASSES.filter((c) => q[c] > 0).map((c) => (
                  <span
                    key={c}
                    className={`q-${c}`}
                    style={{ flexGrow: q[c] }}
                    onMouseEnter={() => setTip({ phase, cls: c })}
                    aria-label={`${t(`profile.class.${c}`)}: ${q[c]} (${pct(q[c], q.moves)})`}
                  >
                    {q[c] / q.moves >= MIN_LABEL_SHARE ? pct(q[c], q.moves) : ''}
                    {tip?.phase === phase && tip.cls === c && (
                      <span className="tooltip" role="tooltip">
                        <strong>{t(`profile.class.${c}`)}</strong> {q[c]} / {q.moves} ({pct(q[c], q.moves)})
                      </span>
                    )}
                  </span>
                ))}
              </div>
            ) : (
              <span className="muted small">{t('profile.noMoves')}</span>
            )}
          </div>
        )
      })}
      <details className="table-view">
        <summary>{t('profile.tableView')}</summary>
        <table>
          <thead>
            <tr>
              <th>{t('profile.phaseCol')}</th>
              {CLASSES.map((c) => (
                <th key={c}>{t(`profile.class.${c}`)}</th>
              ))}
              <th>{t('profile.moves')}</th>
            </tr>
          </thead>
          <tbody>
            {PHASES.map((phase) => {
              const q = quality[phase]
              return (
                <tr key={phase}>
                  <td>{t(`profile.phase.${phase}`)}</td>
                  {CLASSES.map((c) => (
                    <td key={c}>{q ? `${q[c]} (${pct(q[c], q.moves)})` : '—'}</td>
                  ))}
                  <td>{q?.moves ?? 0}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </details>
    </figure>
  )
}
