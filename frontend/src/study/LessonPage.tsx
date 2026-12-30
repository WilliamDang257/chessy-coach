import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { StudyExercise, StudyLesson } from '../api/types'
import { errorText } from '../lib/errors'
import { ExerciseView } from './ExerciseView'
import { OverviewView } from './OverviewView'
import { SectionView } from './SectionView'
import { local } from './text'

/** Bài tập chưa làm đầu tiên; đã làm hết thì bắt đầu lại từ đầu. */
function firstUndone(exercises: StudyExercise[]): number {
  return Math.max(0, exercises.findIndex((e) => e.last_score == null))
}

export function LessonPage({ id }: { id: string }) {
  const { t, i18n } = useTranslation()
  const [lesson, setLesson] = useState<StudyLesson | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [overview, setOverview] = useState(true) // mở bài là thấy Tổng quan trước
  const [section, setSection] = useState(0)
  const [exercise, setExercise] = useState<number | null>(null) // null: đang xem tổng quan hoặc bài giảng

  const load = useCallback(() => {
    api.studyLesson(id).then(setLesson, (e: unknown) => setError(errorText(t, e)))
  }, [id, t])
  useEffect(load, [load])

  if (error) return <p className="error">{error}</p>
  if (!lesson) return <p className="muted">{t('common.loading')}</p>
  const total = lesson.exercises.length
  const finished = exercise !== null && exercise >= total
  const current = exercise !== null && !finished ? lesson.exercises[exercise] : null
  const lastSection = section === lesson.sections.length - 1

  const goNext = () => {
    if (exercise === null) return
    setExercise(exercise + 1)
    if (exercise + 1 >= total) load() // lấy điểm mới
  }

  return (
    <div className="study">
      <p><a href="#/study">← {t('study.back')}</a></p>
      <header className="study-lesson-head">
        <p className="study-card-tags">
          <span className="pill">{t(`study.topic.${lesson.topic}`)}</span>
          <span className="pill">{t(`study.level.${lesson.level}`)}</span>
          {lesson.draft && <span className="pill">{t('study.draft')}</span>}
        </p>
        <h2>{local(lesson.title, i18n.language)}</h2>
        <p className="muted">{local(lesson.intro, i18n.language)}</p>
      </header>
      {lesson.requires.length > 0 && (
        <p className="muted">
          {t('study.requires')}{' '}
          {lesson.requires.map((r) => <a key={r.id} href={`#/study/${r.id}`}>{local(r.title, i18n.language)} </a>)}
        </p>
      )}
      <div className="toolbar">
        <div className="segmented">
          <button aria-pressed={exercise === null && overview} onClick={() => { setExercise(null); setOverview(true) }}>
            {t('study.overview.tab')}
          </button>
          <button aria-pressed={exercise === null && !overview} onClick={() => { setExercise(null); setOverview(false) }}>
            {t('study.theory')}
          </button>
          <button aria-pressed={exercise !== null} onClick={() => setExercise(firstUndone(lesson.exercises))}>
            {t('study.exercises')}
          </button>
        </div>
        {exercise === null && !overview && (
          <div className="study-steps">
            {lesson.sections.map((s, i) => {
              const label = t('study.part', { n: i + 1, title: local(s.title, i18n.language) })
              return (
                <button key={i} aria-pressed={i === section} aria-label={label} title={label} onClick={() => setSection(i)}>
                  {i + 1}
                </button>
              )
            })}
          </div>
        )}
        {exercise !== null && (
          <div className="study-steps">
            {lesson.exercises.map((e, i) => {
              const label = t('study.exerciseN', { n: i + 1, total })
              const state = e.last_score == null ? '' : e.last_score > 0 ? 'right' : 'wrong'
              return (
                <button key={e.id} className={state} aria-pressed={i === exercise} aria-label={label} title={label} onClick={() => setExercise(i)}>
                  {i + 1}
                </button>
              )
            })}
          </div>
        )}
      </div>

      {exercise === null && overview && (
        <>
          <OverviewView overview={lesson.overview} />
          <div className="study-actions">
            <button className="primary" onClick={() => setOverview(false)}>{t('study.overview.next')}</button>
          </div>
        </>
      )}
      {exercise === null && !overview && (
        <>
          <SectionView key={section} section={lesson.sections[section]} />
          <div className="study-actions">
            <button disabled={section === 0} onClick={() => setSection(section - 1)}>{t('study.prev')}</button>
            {lastSection ? (
              <button className="primary" onClick={() => setExercise(firstUndone(lesson.exercises))}>
                {t('study.toExercises')}
              </button>
            ) : (
              <button className="primary" onClick={() => setSection(section + 1)}>{t('study.next')}</button>
            )}
            <span className="muted small">{section + 1}/{lesson.sections.length}</span>
          </div>
        </>
      )}
      {current && exercise !== null && (
        <>
          <p className="muted">
            {t('study.exerciseN', { n: exercise + 1, total })}
            {current.key && ` · ★ ${t('study.keyExercise')}`}
          </p>
          <ExerciseView
            key={current.id}
            exercise={current}
            source="lesson"
            next={
              <button className="primary" onClick={goNext}>
                {t(exercise + 1 < total ? 'study.nextExercise' : 'study.finish')}
              </button>
            }
          />
        </>
      )}
      {finished && (
        <section className="card">
          <p>{t('study.lessonDone', { score: lesson.progress.score })}</p>
          <div className="study-actions">
            <button onClick={() => setExercise(0)}>{t('study.again')}</button>
            <a className="button primary" href="#/study">{t('study.backToStudy')}</a>
          </div>
        </section>
      )}
      <p className="muted small">{t('study.sources', { list: lesson.sources.join(', ') })}</p>
    </div>
  )
}

/** Ôn các bài tập đến hạn, trộn từ mọi bài học. */
export function StudyReviewPage() {
  const { t, i18n } = useTranslation()
  const [queue, setQueue] = useState<StudyExercise[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api.studyDue().then((d) => setQueue(d.exercises), (e: unknown) => setError(errorText(t, e)))
  }, [t])

  if (error) return <p className="error">{error}</p>
  if (!queue) return <p className="muted">{t('common.loading')}</p>
  const current = queue[0]
  return (
    <div className="study">
      <p><a href="#/study">← {t('study.back')}</a></p>
      <h2>{t('study.review')}</h2>
      {!current && <p className="empty">{t('study.reviewDone')}</p>}
      {current && (
        <>
          <p className="muted">
            <a href={`#/study/${current.lesson_id}`}>{current.lesson_title && local(current.lesson_title, i18n.language)}</a>
            {' · '}
            {t('study.due', { count: queue.length })}
          </p>
          <ExerciseView
            key={current.id}
            exercise={current}
            source="review"
            next={
              <button className="primary" onClick={() => setQueue(queue.slice(1))}>
                {t(queue.length > 1 ? 'study.nextExercise' : 'study.finish')}
              </button>
            }
          />
        </>
      )}
    </div>
  )
}
