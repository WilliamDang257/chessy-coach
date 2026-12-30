import { useCallback, useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { OpeningCharacter, StudyDrills, StudyLessonSummary, StudyRecommendations, StudySummary, StudyTopic } from '../api/types'
import { errorText } from '../lib/errors'
import { Icon } from '../lib/icons'
import { Stat } from '../lib/Stat'
import { LineChart, type Series } from '../profile/charts'
import { MiniBoard } from './MiniBoard'
import { local, reasonText } from './text'

const TOPIC_COLOR: Record<StudyTopic, string> = {
  openings: 'var(--series-1)',
  middlegame: 'var(--text-muted)',
  pawn_endgame: 'var(--series-2)',
  rook_endgame: 'var(--accent)',
}
type Side = 'all' | 'white' | 'black'
const SIDES: Side[] = ['all', 'white', 'black']
const FIRST_MOVES = ['all', 'e4', 'd4'] as const
type FirstMove = (typeof FIRST_MOVES)[number]
const CHARACTERS: OpeningCharacter[] = ['open', 'semi_open', 'closed', 'semi_closed']
interface OpeningFilter {
  side: Side
  first: FirstMove
  character: OpeningCharacter | null
}
const NO_FILTER: OpeningFilter = { side: 'all', first: 'all', character: null }

function matches(x: StudyLessonSummary, f: OpeningFilter): boolean {
  return (
    (f.side === 'all' || x.openings.some((o) => o.color === f.side)) &&
    (f.first === 'all' || x.opening?.first_move === f.first) &&
    (f.character === null || x.opening?.character === f.character)
  )
}

/** Gộp các bài liền nhau cùng họ khai cuộc (backend đã xếp cạnh nhau). */
function byGroup(lessons: StudyLessonSummary[]): [string, StudyLessonSummary[]][] {
  const groups = new Map<string, StudyLessonSummary[]>()
  for (const x of lessons) {
    const name = x.opening?.group ?? x.id
    groups.set(name, [...(groups.get(name) ?? []), x])
  }
  return [...groups]
}

/** Vòng tiến độ của một chủ đề; con số ở giữa là điểm 0–100. */
function Ring({ value }: { value: number }) {
  return (
    <svg className="study-ring" viewBox="0 0 36 36" aria-hidden="true">
      <circle cx="18" cy="18" r="15.9" />
      <circle className="value" cx="18" cy="18" r="15.9" pathLength="100" strokeDasharray={`${value} 100`} />
      <text x="18" y="18.5">{value}</text>
    </svg>
  )
}

function Practice({ due, drills }: { due: number; drills: StudyDrills | null }) {
  const { t } = useTranslation()
  const quiz = (drills?.stats ?? []).filter((s) => s.kind === 'quiz')
  const total = quiz.reduce((n, s) => n + s.total, 0)
  const best = Math.max(0, ...(drills?.stats ?? []).filter((s) => s.kind === 'coords').map((s) => s.best))
  return (
    <section>
      <h3>{t('study.practice')}</h3>
      <div className="study-practice">
        <a className="study-tile" href="#/study/quiz">
          <Icon name="quiz" size={24} />
          <strong>{t('study.quiz.title')}</strong>
          <span>{t('study.quiz.about')}</span>
          {total > 0 && (
            <span className="study-tile-note">
              {t('study.quiz.history', {
                plays: quiz.reduce((n, s) => n + s.plays, 0),
                pct: Math.round((quiz.reduce((n, s) => n + s.correct, 0) / total) * 100),
              })}
            </span>
          )}
        </a>
        <a className="study-tile" href="#/study/coordinates">
          <Icon name="target" size={24} />
          <strong>{t('study.coords.title')}</strong>
          <span>{t('study.coords.about')}</span>
          {best > 0 && <span className="study-tile-note">{t('study.coords.best', { n: best })}</span>}
        </a>
        <a className="study-tile" href="#/study/review">
          <Icon name="review" size={24} />
          <strong>{t('study.review')}</strong>
          <span>{due > 0 ? t('study.due', { count: due }) : t('study.reviewNone')}</span>
        </a>
      </div>
    </section>
  )
}

function Recommended({
  data,
  lessons,
  onDismiss,
}: {
  data: StudyRecommendations
  lessons: StudyLessonSummary[]
  onDismiss: (id: string) => void
}) {
  const { t, i18n } = useTranslation()
  if (data.items.length === 0) return null
  return (
    <section>
      <h3>{t('study.recommended')}</h3>
      <p className="muted small">
        {data.personalized ? t('study.fromGames', { count: data.games }) : t('study.notPersonal')}
      </p>
      <ul className="study-recs">
        {data.items.map((r) => {
          const cover = lessons.find((x) => x.id === r.lesson_id)?.cover
          return (
            <li key={r.lesson_id} className="card">
              {cover?.fen && <MiniBoard fen={cover.fen} orientation={cover.orientation} />}
              <div>
                <strong>{local(r.title, i18n.language)}</strong>
                <p className="muted small">{t(`study.topic.${r.topic}`)} · {t(`study.level.${r.level}`)}</p>
                {r.prerequisite_for && (
                  <p className="small">{t('study.first', { title: local(r.prerequisite_for, i18n.language) })}</p>
                )}
                {r.reasons.map((reason, i) => (
                  <p key={i} className="small">
                    {reasonText(t, reason)}
                    {reason.examples.map((e, n) => (
                      <span key={`${e.game_id}-${e.ply}`}>
                        {' '}· <a href={`#/games/${e.game_id}?ply=${e.ply}`}>{t('study.example', { n: n + 1 })}</a>
                      </span>
                    ))}
                  </p>
                ))}
                <div className="study-actions">
                  <a className="button" href={`#/study/${r.lesson_id}`}>
                    {t(r.progress.state === 'new' ? 'study.start' : 'study.continue')}
                  </a>
                  <button className="link" onClick={() => onDismiss(r.lesson_id)}>{t('study.later')}</button>
                </div>
              </div>
            </li>
          )
        })}
      </ul>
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

function LessonCard({ lesson }: { lesson: StudyLessonSummary }) {
  const { t, i18n } = useTranslation()
  const p = lesson.progress
  return (
    <li className="study-card">
      {lesson.cover.fen && <MiniBoard fen={lesson.cover.fen} orientation={lesson.cover.orientation} />}
      <div className="study-card-body">
        <a href={`#/study/${lesson.id}`}>{local(lesson.title, i18n.language)}</a>
        <p className="muted small">
          {t(`study.level.${lesson.level}`)}
          {lesson.repertoire_times > 0 && ` · ${t('study.repertoire')}`}
        </p>
        <p className="study-card-tags">
          <span className="pill">{t(`study.state.${p.state}`)}</span>
          {p.needs_review && <span className="pill status-pending">{t('study.needsReview')}</span>}
          {lesson.draft && <span className="pill">{t('study.draft')}</span>}
        </p>
        {lesson.impact && <Impact impact={lesson.impact} />}
        <div className="study-card-progress">
          <progress max={p.total} value={p.done} aria-label={t('study.done', { done: p.done, total: p.total })} />
          <span className="muted small">{p.done}/{p.total}</span>
        </div>
      </div>
    </li>
  )
}

/** Lọc khai cuộc theo bên cầm quân, nước đầu và kiểu thế cờ. */
function OpeningFilters({ value, count, onChange }: { value: OpeningFilter; count: number; onChange: (f: OpeningFilter) => void }) {
  const { t } = useTranslation()
  return (
    <div className="filter-bar">
      <div className="segmented" role="group" aria-label={t('study.filter.side')}>
        {SIDES.map((x) => (
          <button key={x} aria-pressed={value.side === x} onClick={() => onChange({ ...value, side: x })}>{t(`study.side.${x}`)}</button>
        ))}
      </div>
      <div className="segmented" role="group" aria-label={t('study.filter.first')}>
        {FIRST_MOVES.map((x) => (
          <button key={x} aria-pressed={value.first === x} onClick={() => onChange({ ...value, first: x })}>
            {x === 'all' ? t('study.filter.anyMove') : `1.${x}`}
          </button>
        ))}
      </div>
      <div className="chips" role="group" aria-label={t('study.filter.character')}>
        {CHARACTERS.map((x) => (
          <button
            key={x}
            className={`chip-btn${value.character === x ? ' active' : ''}`}
            aria-pressed={value.character === x}
            title={t(`study.characterHint.${x}`)}
            onClick={() => onChange({ ...value, character: value.character === x ? null : x })}
          >
            {t(`study.character.${x}`)}
          </button>
        ))}
      </div>
      <span className="muted small">{t('study.filter.count', { count })}</span>
      <p className="muted small filter-note">
        {value.character ? t(`study.characterHint.${value.character}`) : t('study.filter.note')}
      </p>
    </div>
  )
}

export function StudyPage() {
  const { t } = useTranslation()
  const [data, setData] = useState<StudySummary | null>(null)
  const [recs, setRecs] = useState<StudyRecommendations | null>(null)
  const [drills, setDrills] = useState<StudyDrills | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [picked, setPicked] = useState<StudyTopic | null>(null)
  const [filter, setFilter] = useState<OpeningFilter>(NO_FILTER)

  const loadRecs = useCallback(() => {
    api.studyRecommendations().then(setRecs, (e: unknown) => setError(errorText(t, e)))
  }, [t])
  useEffect(() => {
    api.study().then(setData, (e: unknown) => setError(errorText(t, e)))
    api.studyDrills().then(setDrills, () => {}) // chỉ để hiện kỷ lục: lỗi thì bỏ qua
    loadRecs()
  }, [t, loadRecs])

  const topics = useMemo(() => (data?.topics ?? []).filter((s) => s.lessons > 0), [data])
  const topic = picked ?? topics[0]?.topic
  const lessons = useMemo(
    () => (data?.lessons ?? []).filter((x) => x.topic === topic && (topic !== 'openings' || matches(x, filter))),
    [data, topic, filter],
  )
  if (!data) return error ? <p className="error">{error}</p> : <p className="muted">{t('common.loading')}</p>
  const a = data.activity
  const series: Series[] = topics.map((s) => ({
    name: t(`study.topic.${s.topic}`),
    color: TOPIC_COLOR[s.topic],
    points: data.history.map((h) => ({ x: Date.parse(h.date), y: h[s.topic] })),
  }))
  const mastered = topics.reduce((n, s) => n + s.mastered, 0)

  return (
    <div className="study study-home">
      <header>
        <h2>{t('study.title')}</h2>
        <p className="muted">{t('study.intro')}</p>
      </header>
      {error && <p className="error">{error}</p>}
      <div className="stats">
        <Stat value={`${mastered}/${data.lessons.length}`} label={t('study.stats.mastered')} />
        <Stat value={a.week_exercises} label={t('study.stats.week')} />
        <Stat value={a.week_minutes} label={t('study.stats.minutes')} />
        {a.review_rate !== null && <Stat value={`${Math.round(a.review_rate * 100)}%`} label={t('study.stats.review')} />}
      </div>
      <Practice due={data.due_count} drills={drills} />
      {recs && (
        <Recommended
          data={recs}
          lessons={data.lessons}
          onDismiss={(id) => void api.dismissLesson(id).then(loadRecs, (e: unknown) => setError(errorText(t, e)))}
        />
      )}
      {data.lessons.length === 0 && <p className="empty">{t('study.empty')}</p>}
      {topics.length > 0 && (
        <section>
          <h3>{t('study.lessons')}</h3>
          <div className="study-topics">
            {topics.map((s) => (
              <button key={s.topic} aria-pressed={s.topic === topic} onClick={() => setPicked(s.topic)}>
                <Ring value={Math.round(s.score)} />
                <span>
                  <strong>{t(`study.topic.${s.topic}`)}</strong>
                  <span className="muted small">{t('study.topicStats', { ...s })}</span>
                </span>
              </button>
            ))}
          </div>
          {topic === 'openings' ? (
            <>
              <OpeningFilters value={filter} count={lessons.length} onChange={setFilter} />
              {lessons.length === 0 && (
                <div className="empty">
                  <p>{t('study.filter.none')}</p>
                  <button onClick={() => setFilter(NO_FILTER)}>{t('study.filter.clear')}</button>
                </div>
              )}
              <div className="study-groups">
                {byGroup(lessons).map(([name, items]) => (
                  <section key={name} className={`study-group span-${Math.min(items.length, 3)}`}>
                    <h4>
                      {name}
                      {items[0].opening?.character && (
                        <span className="muted small"> {t(`study.character.${items[0].opening.character}`)}</span>
                      )}
                    </h4>
                    <ul className="study-cards">{items.map((x) => <LessonCard key={x.id} lesson={x} />)}</ul>
                  </section>
                ))}
              </div>
            </>
          ) : (
            <ul className="study-cards">{lessons.map((x) => <LessonCard key={x.id} lesson={x} />)}</ul>
          )}
        </section>
      )}
      {data.history.length > 1 && (
        <section className="card">
          <h3>{t('study.history')}</h3>
          <LineChart series={series} format={(v) => String(Math.round(v))} label={t('study.history')} />
        </section>
      )}
      <p className="muted small">{t('study.masteryHint', data.mastery)}</p>
    </div>
  )
}
