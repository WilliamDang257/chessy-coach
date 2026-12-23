import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { BenchmarkTable, BenchmarkTimeClass, Goal } from '../api/types'
import { metricLabel } from '../goals/GoalsPage'
import { errorText } from '../lib/errors'
import { formatMetric } from '../lib/metrics'
import { BenchmarkStatus } from '../settings/BenchmarkStatus'

const TIME_CLASSES: BenchmarkTimeClass[] = ['blitz', 'rapid', 'classical']
// Bảng được công cụ dựng lại sau mỗi đợt ván phân tích xong; hỏi lại định kỳ để thấy số mới.
const POLL_MS = 60_000

function when(iso: string | null | undefined): string {
  return iso ? new Date(iso).toLocaleString() : '—'
}

/** Trang Mức chuẩn: p25/trung vị/p75 của từng chỉ số theo dải Elo Lichess, cho một thể thức. */
export function BenchmarksPage() {
  const { t } = useTranslation()
  const [timeClass, setTimeClass] = useState<BenchmarkTimeClass>('blitz')
  const [data, setData] = useState<BenchmarkTable | null>(null)
  const [goals, setGoals] = useState<Goal[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.goals().then(setGoals, () => {})
  }, [])

  useEffect(() => {
    let cancelled = false
    const load = () =>
      api.benchmarks(timeClass).then(
        (d) => {
          if (cancelled) return
          setData(d)
          setError(null)
        },
        (e: unknown) => !cancelled && setError(errorText(t, e)),
      )
    void load()
    const timer = window.setInterval(() => void load(), POLL_MS)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [timeClass, t])

  const shown = data?.time_class === timeClass ? data : null
  const goalBands = new Set(goals.filter((g) => g.time_class === timeClass).map((g) => g.target_band))
  const table = shown?.table

  return (
    <div className="benchmarks">
      <div className="toolbar">
        <h2>{t('benchmarks.title')}</h2>
        <label className="inline">
          {t('profile.timeClass')}
          <select value={timeClass} onChange={(e) => setTimeClass(e.target.value as BenchmarkTimeClass)}>
            {TIME_CLASSES.map((tc) => (
              <option key={tc} value={tc}>
                {t(`profile.tc.${tc}`)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="muted">{t('benchmarks.intro')}</p>
      {error && <p className="error">{error}</p>}
      {!shown && !error && <p>{t('common.loading')}</p>}
      {shown && (
        <>
          {table?.installed && (
            <p className="muted small">
              {t(table.source === 'live' ? 'benchmarks.sourceLive' : 'benchmarks.sourceBundled', { when: when(table.built_at) })}
              {table.sample_source && <> · {t('benchmarks.sample', { source: table.sample_source })}</>}
              {table.engine_version && <> · {t('benchmarks.engine', { engine: table.engine_version, depth: table.depth })}</>}
            </p>
          )}
          {shown.status === 'missing' && <p className="notice">{t('benchmarks.missing')}</p>}
          {shown.status === 'benchmark_mismatch' && <p className="notice">{t('benchmarks.mismatch')}</p>}
          {shown.status !== 'missing' && shown.bands.length === 0 && (
            <p className="notice">{t('benchmarks.noTimeClass', { tc: t(`profile.tc.${timeClass}`) })}</p>
          )}
          {shown.bands.length > 0 && (
            <div className="table-scroll">
              <table className="benchmark-table">
                <thead>
                  <tr>
                    <th>{t('benchmarks.colMetric')}</th>
                    {shown.bands.map((b) => (
                      <th key={b.band} className={goalBands.has(b.band) ? 'goal-band' : undefined}>
                        {b.band}
                        <span className="muted small">{t('benchmarks.games', { n: b.games })}</span>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {shown.metrics.map((m) => (
                    <tr key={`${m.metric}-${m.phase}`}>
                      <th scope="row">
                        {metricLabel(t, m)}
                        <span className="muted small"> {m.dir > 0 ? '↑' : '↓'}</span>
                      </th>
                      {shown.bands.map((b) => {
                        const v = m.values[b.band]
                        return (
                          <td key={b.band} className={goalBands.has(b.band) ? 'goal-band' : undefined}>
                            {v ? (
                              <>
                                <strong>{formatMetric(m.metric, v.median)}</strong>
                                <span className="muted small">
                                  {formatMetric(m.metric, v.p25)}–{formatMetric(m.metric, v.p75)}
                                </span>
                              </>
                            ) : (
                              '—'
                            )}
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="muted small">
            {t('benchmarks.legend')}
            {timeClass === 'blitz' && <> {t('benchmarks.bandMin', { elo: shown.band_min })}</>}
            {goalBands.size > 0 && <> {t('benchmarks.goalBand')}</>}
          </p>
        </>
      )}
      <BenchmarkStatus />
    </div>
  )
}
