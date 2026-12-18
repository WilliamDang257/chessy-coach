import { useEffect, useState } from 'react'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { BenchmarkStatus as Status } from '../api/types'

const POLL_MS = 30_000

function duration(t: TFunction, seconds: number): string {
  if (seconds < 3600) return t('benchmark.minutes', { n: Math.max(1, Math.round(seconds / 60)) })
  return t('benchmark.hours', { n: (seconds / 3600).toFixed(1) })
}

function when(iso: string | null | undefined): string {
  return iso ? new Date(iso).toLocaleString() : '—'
}

/** Bảng mức chuẩn: bảng đang cài và tiến trình phân tích ván mẫu (``tools.benchmark_builder analyse``). */
export function BenchmarkStatus() {
  const { t } = useTranslation()
  const [status, setStatus] = useState<Status | null>(null)
  const running = status?.analysis?.state === 'running'

  useEffect(() => {
    let cancelled = false
    const load = () => api.benchmarkStatus().then((s) => !cancelled && setStatus(s), () => {})
    load()
    // Chỉ hỏi lại định kỳ khi đang phân tích.
    const timer = running ? window.setInterval(load, POLL_MS) : undefined
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [running])

  if (!status) return null
  const a = status.analysis
  const pct = a && a.target > 0 ? Math.min(100, Math.round((a.done / a.target) * 100)) : 0
  const classes = a ? [...new Set(a.bands.map((b) => b.time_class))] : []

  return (
    <section className="benchmark-status">
      <h3>{t('benchmark.title')}</h3>
      <p>
        {status.table.installed
          ? t('benchmark.installed', { when: when(status.table.built_at), groups: status.table.groups ?? 0 })
          : t('benchmark.notInstalled')}
      </p>
      {!a && <p className="muted">{t('benchmark.noRun')}</p>}
      {a && (
        <>
          <p>
            <strong>{t(`benchmark.state.${a.state}`)}</strong>
            {' · '}
            {t('benchmark.games', { done: a.done, target: a.target, pct })}
          </p>
          <div
            className="gap-bar"
            role="progressbar"
            aria-label={t('benchmark.title')}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={pct}
          >
            <span style={{ width: `${pct}%` }} />
          </div>
          <p className="muted">
            {a.run.seconds_per_game != null && t('benchmark.rate', { s: Math.round(a.run.seconds_per_game), workers: a.workers ?? 1 })}
            {a.run.eta_s != null && <> · {t('benchmark.eta', { time: duration(t, a.run.eta_s) })}</>}
            {' · '}
            {t('benchmark.updated', { when: when(a.updated_at) })}
          </p>
          {a.state === 'stalled' && <p className="muted">{t('benchmark.stalledHint')}</p>}
          {a.state === 'finished' && <p className="muted">{t('benchmark.buildHint')}</p>}
          <details>
            <summary>{t('benchmark.byBand')}</summary>
            {classes.map((tc) => (
              <table key={tc} className="benchmark-bands">
                <caption>{tc}</caption>
                <thead>
                  <tr>
                    <th>{t('benchmark.band')}</th>
                    <th>{t('benchmark.done')}</th>
                  </tr>
                </thead>
                <tbody>
                  {a.bands
                    .filter((b) => b.time_class === tc)
                    .map((b) => (
                      <tr key={b.band}>
                        <td>{b.band}</td>
                        <td>
                          {b.done}/{b.target}
                          {b.failed > 0 && <span className="muted"> · {t('benchmark.failed', { n: b.failed })}</span>}
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            ))}
          </details>
        </>
      )}
    </section>
  )
}
