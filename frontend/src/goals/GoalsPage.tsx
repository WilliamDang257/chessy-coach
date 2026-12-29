import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { GapAnalysis, GapMetric, Goal, GoalInput } from '../api/types'
import { errorText } from '../lib/errors'
import { ConfirmDialog } from '../lib/Dialog'
import { formatMetric } from '../lib/metrics'

function defaultDeadline(): string {
  const d = new Date()
  d.setMonth(d.getMonth() + 6)
  return d.toISOString().slice(0, 10)
}

function GoalForm({ onCreated }: { onCreated: (g: Goal) => void }) {
  const { t } = useTranslation()
  const [form, setForm] = useState<GoalInput>({
    target_elo: 1500,
    platform: 'chesscom',
    time_class: 'rapid',
    deadline: defaultDeadline(),
    minutes_per_week: 300,
  })
  const [error, setError] = useState<string | null>(null)
  const set = <K extends keyof GoalInput>(key: K, value: GoalInput[K]) => setForm((f) => ({ ...f, [key]: value }))

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      onCreated(await api.createGoal(form))
    } catch (err) {
      setError(errorText(t, err))
    }
  }

  return (
    <form className="goal-form" onSubmit={submit}>
      <h3>{t('goals.newTitle')}</h3>
      <label>
        {t('goals.targetElo')}
        <input type="number" min={100} max={3500} value={form.target_elo} onChange={(e) => set('target_elo', Number(e.target.value))} />
      </label>
      <label>
        {t('goals.platform')}
        <select value={form.platform} onChange={(e) => set('platform', e.target.value as GoalInput['platform'])}>
          <option value="chesscom">Chess.com</option>
          <option value="lichess">Lichess</option>
        </select>
      </label>
      <label>
        {t('goals.timeClass')}
        <select value={form.time_class} onChange={(e) => set('time_class', e.target.value as GoalInput['time_class'])}>
          <option value="rapid">rapid</option>
          <option value="classical">classical</option>
          <option value="blitz">blitz</option>
        </select>
      </label>
      <label>
        {t('goals.deadline')}
        <input type="date" value={form.deadline} onChange={(e) => set('deadline', e.target.value)} />
      </label>
      <label>
        {t('goals.minutesPerWeek')}
        <input type="number" min={10} max={10080} value={form.minutes_per_week} onChange={(e) => set('minutes_per_week', Number(e.target.value))} />
      </label>
      <button type="submit">{t('goals.create')}</button>
      {error && <p className="error">{error}</p>}
    </form>
  )
}

export function metricLabel(t: (k: string) => string, m: { metric: string; phase: string }): string {
  const name = t(`metric.${m.metric}`)
  return m.phase === 'all' ? name : `${name} (${t(`game.phase.${m.phase}`)})`
}

function MetricRow({ m, maxGap }: { m: GapMetric; maxGap: number }) {
  const { t } = useTranslation()
  const better = m.gap === 0
  return (
    <tr>
      <td>
        {metricLabel(t, m)}
        <span className="muted small"> {m.dir > 0 ? '↑' : '↓'}</span>
      </td>
      <td>
        <strong>{formatMetric(m.metric, m.value)}</strong>
        {m.low !== null && m.high !== null && (
          <span className="muted small"> ({formatMetric(m.metric, m.low)}–{formatMetric(m.metric, m.high)})</span>
        )}
      </td>
      <td>
        {m.band_median !== undefined ? (
          <>
            {formatMetric(m.metric, m.band_median)}
            <span className="muted small"> ({formatMetric(m.metric, m.band_p25)}–{formatMetric(m.metric, m.band_p75)})</span>
          </>
        ) : (
          '—'
        )}
      </td>
      <td>
        {m.insufficient_samples ? (
          <span className="muted small">
            {t('goals.fewSamples', { ...m.insufficient_samples, unit: t(`goals.sampleUnit.${m.metric}`) })}
          </span>
        ) : m.gap === undefined ? '—' : better ? <span className="ok">{t('goals.reached')}</span> : (
          <span className="gap-cell">
            <span className="gap-bar">
              <span style={{ width: `${(m.gap / maxGap) * 100}%` }} />
            </span>
            {m.gap.toFixed(1)}
          </span>
        )}
      </td>
    </tr>
  )
}

function maxGap(metrics: GapMetric[]): number {
  return Math.max(1, ...metrics.map((m) => m.gap ?? 0))
}

function GoalView({ goal, onAbandon }: { goal: Goal; onAbandon: () => void }) {
  const { t } = useTranslation()
  const [gap, setGap] = useState<GapAnalysis | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.goalGap(goal.goal_id).then(setGap, (e: unknown) => setError(errorText(t, e)))
  }, [goal.goal_id, t])

  const platform = goal.platform === 'chesscom' ? 'Chess.com' : 'Lichess'
  return (
    <div className="goal">
      <h3>{t('goals.summary', { elo: goal.target_elo, timeClass: goal.time_class, platform, deadline: goal.deadline })}</h3>
      <p>
        {t('goals.current', { elo: goal.current_elo ?? '?' })} ·{' '}
        {t('goals.band', { band: goal.target_band, lichess: goal.target_lichess_elo })}
        {goal.platform === 'chesscom' && <span className="muted"> {t('goals.converted')}</span>}
      </p>
      {error && <p className="error">{error}</p>}
      {!gap && !error && <p>{t('common.loading')}</p>}
      {gap && (
        <>
          <p className="muted">
            {gap.sample_games > 0
              ? t('goals.window', { n: gap.sample_games, from: gap.window.from?.slice(0, 10), to: gap.window.to?.slice(0, 10) })
              : t('goals.noGames')}
          </p>
          {gap.insufficient_data?.map((r) => (
            <p key={r.reason} className="notice">{t(`goals.insufficient.${r.reason}`, r as Record<string, unknown>)}</p>
          ))}
          {gap.top_weaknesses.length > 0 && (
            <section>
              <h4>{t('goals.weaknesses')}</h4>
              <ol>
                {gap.top_weaknesses.map((w) => (
                  <li key={`${w.metric}-${w.phase}`}>
                    {metricLabel(t, w)}
                    {w.focus_topics.length > 0 && (
                      <span className="muted"> · {t('goals.focus')}: {w.focus_topics.map((m) => t(`motif.${m}`)).join(', ')}</span>
                    )}
                  </li>
                ))}
              </ol>
            </section>
          )}
          {gap.metrics.length > 0 && (
            <table className="metrics">
              <thead>
                <tr>
                  <th>{t('goals.colMetric')}</th>
                  <th>{t('goals.colYou')}</th>
                  <th>{t('goals.colBand', { band: gap.band })}</th>
                  <th>{t('goals.colGap')}</th>
                </tr>
              </thead>
              <tbody>
                {gap.metrics.map((m) => (
                  <MetricRow key={`${m.metric}-${m.phase}`} m={m} maxGap={maxGap(gap.metrics)} />
                ))}
              </tbody>
            </table>
          )}
          <p className="muted small">{t('goals.legend')}</p>
        </>
      )}
      <button className="danger sm" onClick={onAbandon}>{t('goals.abandon')}</button>
    </div>
  )
}

export function GoalsPage() {
  const { t } = useTranslation()
  const [goals, setGoals] = useState<Goal[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    api.goals().then(setGoals, (e: unknown) => setError(errorText(t, e)))
  }, [t])
  useEffect(load, [load])

  const [confirming, setConfirming] = useState<number | null>(null)
  const abandon = async (id: number) => {
    setConfirming(null)
    await api.abandonGoal(id).catch(() => {})
    load()
  }

  return (
    <div className="goals">
      <h2>{t('goals.title')}</h2>
      <p className="muted">{t('goals.intro')}</p>
      {error && <p className="error">{error}</p>}
      {goals === null && !error && <p>{t('common.loading')}</p>}
      {goals?.map((g) => <GoalView key={g.goal_id} goal={g} onAbandon={() => setConfirming(g.goal_id)} />)}
      {goals !== null && goals.length === 0 && <GoalForm onCreated={(g) => setGoals([g])} />}
      {confirming !== null && (
        <ConfirmDialog
          danger
          title={t('goals.abandonConfirm')}
          confirmLabel={t('goals.abandon')}
          onConfirm={() => void abandon(confirming)}
          onCancel={() => setConfirming(null)}
        />
      )}
    </div>
  )
}
