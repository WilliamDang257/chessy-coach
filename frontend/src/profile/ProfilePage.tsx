import { useEffect, useState } from 'react'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { ProfileData, ProfileSkill, StudySummary } from '../api/types'
import { metricLabel } from '../goals/GoalsPage'
import { errorText } from '../lib/errors'
import { formatMetric } from '../lib/metrics'
import { LineChart, QualityBars, type Series } from './charts'
import { NotesSection } from './NotesSection'

const PLATFORM_COLOR: Record<string, string> = { chesscom: 'var(--series-1)', lichess: 'var(--series-2)' }
const KEY_METRICS = ['blunders_per_game', 'missed_tactic_rate', 'avg_wp_drop', 'conversion_rate', 'timeout_loss_rate', 'low_time_blunder_rate', 'theory_depth', 'wp_end_of_opening']

type Filters = { platform: string; time_class: string; games: string }

/** So với trung vị dải mức chuẩn, theo hướng tốt của chỉ số (`dir`). */
function verdict(s: ProfileSkill): 'better' | 'worse' | 'even' | null {
  if (!s.benchmark) return null
  const diff = s.dir * (s.value - s.benchmark.median)
  const tol = Math.abs(s.benchmark.median) * 0.03
  return diff > tol ? 'better' : diff < -tol ? 'worse' : 'even'
}

function Tile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="tile">
      <span className="tile-label">{label}</span>
      <span className="tile-value">{value}</span>
      {sub && <span className="tile-sub">{sub}</span>}
    </div>
  )
}

export function ProfilePage() {
  const { t } = useTranslation()
  const [filters, setFilters] = useState<Filters>({ platform: 'all', time_class: '', games: '100' })
  const [data, setData] = useState<ProfileData | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [trendMetric, setTrendMetric] = useState('blunders_per_game')
  const [study, setStudy] = useState<StudySummary | null>(null)

  useEffect(() => {
    api.study().then(setStudy, () => {}) // mục phụ: lỗi thì chỉ ẩn phần Study
  }, [])

  useEffect(() => {
    let cancelled = false
    api.profile(filters).then(
      (d) => !cancelled && setData(d),
      (e: unknown) => !cancelled && setError(errorText(t, e)),
    )
    return () => {
      cancelled = true
    }
  }, [filters, t])

  const set = (k: keyof Filters, v: string) => {
    setError(null)
    setFilters((f) => ({ ...f, [k]: v }))
  }
  const pct = (v: number | null | undefined) => (v === null || v === undefined ? '—' : `${v.toFixed(1)}%`)

  const toolbar = (
    <div className="toolbar">
      <h2>{t('profile.title')}</h2>
      <label className="inline">
        {t('profile.platform')}
        <select value={filters.platform} onChange={(e) => set('platform', e.target.value)}>
          <option value="all">{t('profile.allPlatforms')}</option>
          <option value="chesscom">Chess.com</option>
          <option value="lichess">Lichess</option>
        </select>
      </label>
      <label className="inline">
        {t('profile.timeClass')}
        <select value={data?.time_class ?? filters.time_class} onChange={(e) => set('time_class', e.target.value)}>
          {['blitz', 'rapid', 'classical'].map((tc) => (
            <option key={tc} value={tc}>
              {t(`profile.tc.${tc}`)}
            </option>
          ))}
        </select>
      </label>
      <label className="inline">
        {t('profile.window')}
        <select value={filters.games} onChange={(e) => set('games', e.target.value)}>
          <option value="30">{t('profile.lastN', { n: 30 })}</option>
          <option value="100">{t('profile.lastN', { n: 100 })}</option>
          <option value="all">{t('profile.allAnalyzed')}</option>
        </select>
      </label>
    </div>
  )

  if (error) return <div className="profile">{toolbar}<p className="error">{error}</p></div>
  if (!data) return <div className="profile">{toolbar}<p className="muted">{t('common.loading')}</p></div>

  const q = data.move_quality.all
  const skills = new Map(data.skills.filter((s) => s.phase === 'all').map((s) => [s.metric, s]))
  const bpg = skills.get('blunders_per_game')
  const eloSeries: Series[] = data.elo
    .filter((e) => e.history.length > 0)
    .map((e) => ({
      name: e.platform === 'chesscom' ? 'Chess.com' : 'Lichess',
      color: PLATFORM_COLOR[e.platform],
      points: e.history.map((h) => ({ x: Date.parse(h.date), y: h.rating })),
    }))
  const trendMetrics = [...new Set(data.trend.map((p) => p.metric))]
  const trendSeries: Series[] = [
    {
      name: t(`metric.${trendMetric}`),
      color: 'var(--series-1)',
      points: data.trend.filter((p) => p.metric === trendMetric).map((p) => ({ x: Date.parse(p.taken_at), y: p.value })),
    },
  ]

  return (
    <div className="profile">
      {toolbar}
      <p className="muted">
        {data.window.games
          ? t('profile.windowInfo', { n: data.window.games, from: data.window.from, to: data.window.to })
          : t('profile.empty')}{' '}
        {t('profile.noBackfill')}
      </p>

      <div className="tiles">
        <Tile label={t('profile.accuracy')} value={pct(data.accuracy.all)} sub={t('profile.accuracyHint')} />
        <Tile label={t('profile.blunderRate')} value={q ? `${(q.blunder_rate * 100).toFixed(1)}%` : '—'} sub={q ? t('profile.ofMoves', { n: q.moves }) : undefined} />
        <Tile label={t('metric.blunders_per_game')} value={formatMetric('blunders_per_game', bpg?.value)} />
        {data.elo.map((e) => (
          <Tile
            key={e.platform}
            label={`Elo ${e.platform === 'chesscom' ? 'Chess.com' : 'Lichess'}`}
            value={String(e.current)}
            sub={t('profile.peak', { n: e.peak })}
          />
        ))}
      </div>

      <div className="profile-grid">
        <section className="card">
          <h3>{t('profile.accuracyByPhase')}</h3>
          <div className="phase-acc">
            {(['opening', 'middlegame', 'endgame'] as const).map((p) => (
              <div key={p}>
                <span className="muted small">{t(`profile.phase.${p}`)}</span>
                <strong>{pct(data.accuracy[p])}</strong>
              </div>
            ))}
          </div>
          <h3>{t('profile.moveQuality')}</h3>
          <QualityBars quality={data.move_quality} />
        </section>

        <section className="card">
          <h3>{t('profile.elo')}</h3>
          {eloSeries.length ? (
            <LineChart series={eloSeries} format={(v) => String(Math.round(v))} label={t('profile.elo')} />
          ) : (
            <p className="muted">{t('profile.noElo')}</p>
          )}
        </section>
      </div>

      <section className="card">
        <div className="section-head">
          <h3>{t('profile.skills')}</h3>
          <span className="muted small">{benchmarkNote(t, data)}</span>
        </div>
        {data.skills.length === 0 ? (
          <p className="muted">{t('profile.empty')}</p>
        ) : (
          <table className="metrics">
            <thead>
              <tr>
                <th>{t('profile.metric')}</th>
                <th>{t('profile.you')}</th>
                <th>{t('profile.band')}</th>
                <th>{t('profile.compare')}</th>
              </tr>
            </thead>
            <tbody>
              {KEY_METRICS.map((m) => skills.get(m))
                .filter((s): s is ProfileSkill => s !== undefined)
                .map((s) => {
                  const v = verdict(s)
                  return (
                    <tr key={s.metric}>
                      <td>
                        {metricLabel(t, s)} <span className="muted small">{s.dir > 0 ? '↑' : '↓'}</span>
                      </td>
                      <td>
                        <strong>{formatMetric(s.metric, s.value)}</strong>
                        {s.low !== null && s.high !== null && (
                          <span className="muted small"> ({formatMetric(s.metric, s.low)}–{formatMetric(s.metric, s.high)})</span>
                        )}
                      </td>
                      <td>{s.benchmark ? formatMetric(s.metric, s.benchmark.median) : '—'}</td>
                      <td>{v ? <span className={`verdict verdict-${v}`}>{v === 'better' ? '▲' : v === 'worse' ? '▼' : '●'} {t(`profile.verdict.${v}`)}</span> : '—'}</td>
                    </tr>
                  )
                })}
            </tbody>
          </table>
        )}
      </section>

      <div className="profile-grid">
        <section className="card">
          <div className="section-head">
            <h3>{t('profile.trend')}</h3>
            {trendMetrics.length > 0 && (
              <select value={trendMetric} onChange={(e) => setTrendMetric(e.target.value)} aria-label={t('profile.trend')}>
                {trendMetrics.map((m) => (
                  <option key={m} value={m}>
                    {t(`metric.${m}`)}
                  </option>
                ))}
              </select>
            )}
          </div>
          {trendSeries[0].points.length > 1 ? (
            <LineChart series={trendSeries} format={(v) => formatMetric(trendMetric, v)} label={t('profile.trend')} />
          ) : (
            <p className="muted">{t('profile.noTrend')}</p>
          )}
        </section>

        <section className="card">
          <h3>{t('profile.results')}</h3>
          <table className="compact">
            <thead>
              <tr>
                <th />
                <th>{t('profile.win')}</th>
                <th>{t('profile.draw')}</th>
                <th>{t('profile.loss')}</th>
              </tr>
            </thead>
            <tbody>
              {(['white', 'black'] as const).map((c) => (
                <tr key={c}>
                  <td>
                    <span className={`piece-${c}`} /> {t(`profile.color.${c}`)}
                  </td>
                  <td className="result-win">{data.results[c].win}</td>
                  <td>{data.results[c].draw}</td>
                  <td className="result-loss">{data.results[c].loss}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="openings">
            {(['best', 'worst'] as const).map((k) => (
              <div key={k}>
                <h4>{t(`profile.openings.${k}`)}</h4>
                {data.openings[k].length === 0 ? (
                  <p className="muted small">{t('profile.openings.none')}</p>
                ) : (
                  <ul>
                    {data.openings[k].map((o) => (
                      <li key={`${o.family}-${o.color}`}>
                        <span className={`piece-${o.color}`} /> {o.family}{' '}
                        <span className="muted small">
                          {Math.round(o.score * 100)}% · {t('profile.gamesN', { n: o.games })}
                        </span>
                        {k === 'worst' && <OpeningLesson study={study} family={o.family} color={o.color} />}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </div>
        </section>
      </div>

      <NotesSection data={data.move_notes} />

      <div className="profile-grid">
        <section className="card">
          <h3>{t('profile.mindset')}</h3>
          {data.mindset.top.length === 0 ? (
            <p className="muted">{t('profile.noMindset')}</p>
          ) : (
            <ul>
              {data.mindset.top.map((m) => (
                <li key={m.label}>
                  {t(`mindsetName.${m.label}`)} <strong>{Math.round(m.share * 100)}%</strong>
                  {!m.enough && <span className="muted small"> · {t('profile.notEnough')}</span>}
                </li>
              ))}
            </ul>
          )}
          <a className="button" href="#/improve">{t('profile.toImprove')}</a>
        </section>
        <section className="card">
          <h3>{t('profile.puzzles')}</h3>
          {data.puzzle_ratings.length === 0 ? (
            <p className="muted">{t('profile.noPuzzles')}</p>
          ) : (
            <ul className="puzzle-ratings-list">
              {data.puzzle_ratings.slice(0, 8).map((r) => (
                <li key={r.group}>
                  {t(`puzzles.group.${r.group}`, { defaultValue: r.group })} <strong>{Math.round(r.rating)}</strong>{' '}
                  <span className="muted small">± {Math.round(r.rd)} · {t('profile.attempts', { n: r.attempts })}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
      {study && study.lessons.length > 0 && (
        <section className="card">
          <h3>{t('study.profileTitle')}</h3>
          <ul>
            {study.topics.filter((s) => s.lessons > 0).map((s) => (
              <li key={s.topic}>
                {t(`study.topic.${s.topic}`)} <strong>{s.score}/100</strong>{' '}
                <span className="muted small">{t('study.topicStats', { ...s })}</span>
              </li>
            ))}
          </ul>
          <a className="button" href="#/study">{t('study.open')}</a>
        </section>
      )}
    </div>
  )
}

/** Link tới bài Study dạy đúng khai cuộc và màu quân này (nếu có). */
function OpeningLesson({ study, family, color }: { study: StudySummary | null; family: string; color: string }) {
  const { t } = useTranslation()
  const lesson = study?.lessons.find((l) => l.openings.some((o) => o.color === color && o.families.includes(family)))
  return lesson ? <> · <a className="small" href={`#/study/${lesson.id}`}>{t('study.learnOpening')}</a></> : null
}

function benchmarkNote(t: TFunction, data: ProfileData): string {
  const b = data.benchmark
  if (b.status === 'ok' && b.band) return t('profile.bench.ok', { band: b.band })
  return t(`profile.bench.${b.status}`)
}
