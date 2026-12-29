import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { StudyLessonSummary, StudyRecommendations, StudySummary } from '../api/types'
import { errorText } from '../lib/errors'
import { LineChart, type Series } from '../profile/charts'
import { local, reasonText } from './text'

const TOPIC_COLOR = { openings: 'var(--series-1)', pawn_endgame: 'var(--series-2)', rook_endgame: 'var(--accent)' }

function Recommended({ data, onDismiss }: { data: StudyRecommendations; onDismiss: (id: string) => void }) {
  const { t, i18n } = useTranslation()
  if (data.items.length === 0) return null
  return (
    <section className="card">
      <h3>{t('study.recommended')}</h3>
      <p className="muted small">
        {data.personalized ? t('study.fromGames', { count: data.games }) : t('study.notPersonal')}
      </p>
      <ol className="study-recs">
        {data.items.map((r) => (
          <li key={r.lesson_id}>
            <strong>{local(r.title, i18n.language)}</strong>{' '}
            <span className="muted small">{t(`study.topic.${r.topic}`)} · {t(`study.level.${r.level}`)}</span>
            {r.prerequisite_for && <p>{t('study.first', { title: local(r.prerequisite_for, i18n.language) })}</p>}
            <ul>
              {r.reasons.map((reason, i) => (
                <li key={i}>
                  {reasonText(t, reason)}
                  {reason.examples.map((e, n) => (
                    <span key={`${e.game_id}-${e.ply}`}>
                      {' '}· <a href={`#/games/${e.game_id}?ply=${e.ply}`}>{t('study.example', { n: n + 1 })}</a>
                    </span>
                  ))}
                </li>
              ))}
            </ul>
            <div className="study-actions">
              <a className="button" href={`#/study/${r.lesson_id}`}>
                {t(r.progress.state === 'new' ? 'study.start' : 'study.continue')}
              </a>
              <button className="link" onClick={() => onDismiss(r.lesson_id)}>{t('study.later')}</button>
            </div>
          </li>
        ))}
      </ol>
    </section>
  )
}

function Impact({ impact }: { impact: NonNullable<StudyLessonSummary['impact']> }) {
  const { t } = useTranslation()
  const show = (v: number) => (impact.metric === 'score' ? String(Math.round(v * 100)) : v.toFixed(2))
  return (
    <p className="small">
      {t(`study.impact.${impact.metric}`, {
        before: show(impact.before.value),
        after: show(impact.after.value),
        n1: impact.before.games,
        n2: impact.after.games,
      })}{' '}
      <span className="muted">{t('study.impact.note')}</span>
    </p>
  )
}

function LessonRow({ lesson }: { lesson: StudyLessonSummary }) {
  const { t, i18n } = useTranslation()
  const p = lesson.progress
  return (
    <li>
      <div className="study-lesson-head">
        <a href={`#/study/${lesson.id}`}>{local(lesson.title, i18n.language)}</a>
        <span className="pill">{t(`study.state.${p.state}`)}</span>
        {p.needs_review && <span className="pill status-pending">{t('study.needsReview')}</span>}
        {lesson.draft && <span className="pill">{t('study.draft')}</span>}
      </div>
      <p className="muted small">
        {t(`study.level.${lesson.level}`)} · {t('study.done', { done: p.done, total: p.total })}
        {p.done > 0 && ` · ${t('study.score', { score: p.score })}`}
        {lesson.repertoire_times > 0 && ` · ${t('study.repertoire')}`}
      </p>
      {lesson.impact && <Impact impact={lesson.impact} />}
    </li>
  )
}

export function StudyPage() {
  const { t } = useTranslation()
  const [data, setData] = useState<StudySummary | null>(null)
  const [recs, setRecs] = useState<StudyRecommendations | null>(null)
  const [error, setError] = useState<string | null>(null)

  const loadRecs = useCallback(() => {
    api.studyRecommendations().then(setRecs, (e: unknown) => setError(errorText(t, e)))
  }, [t])
  useEffect(() => {
    api.study().then(setData, (e: unknown) => setError(errorText(t, e)))
    loadRecs()
  }, [t, loadRecs])

  if (!data) return error ? <p className="error">{error}</p> : <p className="muted">{t('common.loading')}</p>
  const a = data.activity
  const topics = data.topics.filter((s) => s.lessons > 0)
  const series: Series[] = topics.map((s) => ({
    name: t(`study.topic.${s.topic}`),
    color: TOPIC_COLOR[s.topic],
    points: data.history.map((h) => ({ x: Date.parse(h.date), y: h[s.topic] })),
  }))

  return (
    <div className="study">
      <h2>{t('study.title')}</h2>
      <p className="muted">{t('study.intro')}</p>
      {error && <p className="error">{error}</p>}
      {data.due_count > 0 && (
        <p className="notice">
          {t('study.due', { count: data.due_count })}{' '}
          <a className="button" href="#/study/review">{t('study.review')}</a>
        </p>
      )}
      {recs && (
        <Recommended
          data={recs}
          onDismiss={(id) => void api.dismissLesson(id).then(loadRecs, (e: unknown) => setError(errorText(t, e)))}
        />
      )}
      {data.lessons.length === 0 && <p className="empty">{t('study.empty')}</p>}
      {topics.map((s) => (
        <section key={s.topic} className="card">
          <h3>{t(`study.topic.${s.topic}`)}</h3>
          <p className="small">
            {t('study.score', { score: s.score })} · {t('study.topicStats', { ...s })}
          </p>
          <progress max={100} value={s.score} aria-label={t(`study.topic.${s.topic}`)} />
          <ul className="study-lessons">
            {data.lessons.filter((x) => x.topic === s.topic).map((x) => <LessonRow key={x.id} lesson={x} />)}
          </ul>
        </section>
      ))}
      {data.history.length > 1 && (
        <section className="card">
          <h3>{t('study.history')}</h3>
          <LineChart series={series} format={(v) => String(Math.round(v))} label={t('study.history')} />
        </section>
      )}
      <p className="muted small">
        {t('study.activity', { exercises: a.week_exercises, minutes: a.week_minutes })}{' '}
        {a.review_rate !== null && t('study.reviewRate', { pct: Math.round(a.review_rate * 100) })}{' '}
        {t('study.masteryHint', data.mastery)}
      </p>
    </div>
  )
}
