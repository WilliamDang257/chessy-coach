import type { Score } from '../api/types'
import { formatScore, winProbability } from '../lib/evaluation'

/** Thanh đánh giá dọc. `score` theo góc nhìn Trắng. */
export function EvalBar({ score, orientation }: { score: Score | null; orientation: 'white' | 'black' }) {
  const white = score ? winProbability(score) : 50
  const label = score ? formatScore(score) : ''
  return (
    <div className={`eval-bar ${orientation === 'black' ? 'flipped' : ''}`} role="meter" aria-valuenow={Math.round(white)} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
      <div className="eval-white" style={{ height: `${white}%` }} />
      <span className="eval-label">{label}</span>
    </div>
  )
}
