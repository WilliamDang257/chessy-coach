import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { QuizAnswer, QuizKind, QuizQuestion, StudyDrills, StudyTopic } from '../api/types'
import { errorText } from '../lib/errors'
import { numberedLine } from '../lib/game'
import { StudyBoard } from './StudyBoard'
import { local } from './text'

const TOPICS: StudyTopic[] = ['openings', 'middlegame', 'pawn_endgame', 'rook_endgame']

/** Dạng câu mà lựa chọn là mã cố định: chữ lấy từ i18n theo nhóm này. */
const CHOICE_LABELS: Partial<Record<QuizKind, string>> = { result: 'study.result', character: 'study.character' }
/** Dạng câu đã có tên khai cuộc nằm trong câu hỏi. */
const NAME_IN_QUESTION: QuizKind[] = ['moves_of', 'plan', 'character']

function Question({ q, last, onDone }: { q: QuizQuestion; last: boolean; onDone: (correct: boolean) => void }) {
  const { t, i18n } = useTranslation()
  const [picked, setPicked] = useState<string | null>(null)
  const [answer, setAnswer] = useState<QuizAnswer | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // "why"/"idea" hỏi về nước vừa đi nên bên được hỏi là bên không phải lượt đi.
  const justMoved = q.kind === 'why' || q.kind === 'idea'
  const labels = CHOICE_LABELS[q.kind]
  const side = justMoved ? (q.side === 'white' ? 'black' : 'white') : (q.side ?? 'white')

  const choose = useCallback(
    (choice: string | null) => {
      if (busy || answer) return
      setBusy(true)
      setPicked(choice)
      api
        .studyQuizAnswer(q.id, choice)
        .then((r) => { setAnswer(r); setError(null) }, (e: unknown) => setError(errorText(t, e)))
        .finally(() => setBusy(false))
    },
    [answer, busy, q.id, t],
  )

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const choice = q.choices[Number(e.key) - 1]
      if (choice) choose(choice.id)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [choose, q.choices])

  return (
    <div className="review">
      {q.fen && <StudyBoard fen={q.fen} orientation={q.kind === 'name' ? 'white' : side} lastMove={q.last_move} />}
      <div className="side-col">
        <p className="study-card-tags">
          <span className="pill status-pending">{t(`study.quiz.kind.${q.kind}`)}</span>
          <span className="pill">{t(`study.topic.${q.topic}`)}</span>
        </p>
        {q.params.name && !NAME_IN_QUESTION.includes(q.kind) && <p className="muted">{q.params.name}</p>}
        <p className="study-prompt">
          {q.prompt
            ? local(q.prompt, i18n.language)
            : t(`study.quiz.ask.${q.kind}`, { side: t(`study.color.${side}`), move: q.params.move, name: q.params.name })}
        </p>
        {q.line.length > 0 && <p className="muted small">{numberedLine(q.line)}</p>}
        <div className="study-choices numbered">
          {q.choices.map((c, i) => {
            const right = answer?.answer === c.id
            const wrong = answer !== null && picked === c.id && !right
            return (
              <button
                key={c.id}
                className={right ? 'right' : wrong ? 'wrong' : ''}
                aria-pressed={picked === c.id}
                disabled={busy || answer !== null}
                onClick={() => choose(c.id)}
              >
                <kbd aria-hidden="true">{i + 1}</kbd>
                <span>
                  {labels ? t(`${labels}.${c.id}`) : local(c.text, i18n.language)}
                  {right && ' ✓'}
                  {wrong && ' ✗'}
                </span>
              </button>
            )
          })}
        </div>
        {answer && (
          <div role="status">
            {picked !== null && <p className={answer.correct ? 'ok' : 'bad'}>{t(answer.correct ? 'study.correct' : 'study.wrong')}</p>}
            {answer.explanation && <p>{local(answer.explanation, i18n.language)}</p>}
            <p><a href={`#/study/${q.lesson_id}`}>{t('study.quiz.lesson', { title: local(q.lesson_title, i18n.language) })}</a></p>
          </div>
        )}
        {error && <p className="error">{error}</p>}
        <div className="study-actions">
          {answer ? (
            <button key="next" className="primary" autoFocus onClick={() => onDone(answer.correct)}>
              {t(last ? 'study.quiz.finish' : 'study.quiz.next')}
            </button>
          ) : (
            <button key="skip" disabled={busy} onClick={() => choose(null)}>{t('study.quiz.skip')}</button>
          )}
        </div>
        <p className="muted small">{t('study.quiz.keys')}</p>
      </div>
    </div>
  )
}

/** Trắc nghiệm tổng hợp: chọn chủ đề, làm một lượt câu ngẫu nhiên, xem lại câu sai kèm link bài học. */
export function QuizPage() {
  const { t, i18n } = useTranslation()
  const [topics, setTopics] = useState<StudyTopic[]>([])
  const [drills, setDrills] = useState<StudyDrills | null>(null)
  const [questions, setQuestions] = useState<QuizQuestion[] | null>(null)
  const [results, setResults] = useState<boolean[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const started = useRef(0)

  useEffect(() => {
    api.studyDrills().then(setDrills, (e: unknown) => setError(errorText(t, e)))
  }, [t])

  const start = () => {
    setBusy(true)
    api
      .studyQuiz(topics)
      .then(
        (r) => {
          setError(r.questions.length === 0 ? t('study.quiz.empty') : null)
          setQuestions(r.questions.length > 0 ? r.questions : null)
          setResults([])
          started.current = Date.now()
        },
        (e: unknown) => setError(errorText(t, e)),
      )
      .finally(() => setBusy(false))
  }
  const onDone = (correct: boolean) => {
    if (!questions) return
    const next = [...results, correct]
    setResults(next)
    if (next.length < questions.length) return
    api
      .saveDrill({
        kind: 'quiz',
        variant: topics.length === 0 ? 'all' : [...topics].sort().join(','),
        correct: next.filter(Boolean).length,
        total: next.length,
        seconds: Math.round((Date.now() - started.current) / 1000),
      })
      .catch((e: unknown) => setError(errorText(t, e)))
  }

  const index = results.length
  const finished = questions !== null && index >= questions.length
  const missed = (questions ?? []).filter((_, i) => results[i] === false)
  return (
    <div className="study">
      <p><a href="#/study">← {t('study.back')}</a></p>
      <h2>{t('study.quiz.title')}</h2>
      {error && <p className="error">{error}</p>}
      {!questions && (
        <section className="card study-setup">
          <p>{t('study.quiz.about')}</p>
          <h4>{t('study.quiz.topics')}</h4>
          <div className="study-actions">
            <button className="toggle" aria-pressed={topics.length === 0} onClick={() => setTopics([])}>
              {t('study.allTopics')}
            </button>
            {TOPICS.map((x) => (
              <button
                key={x}
                className="toggle"
                aria-pressed={topics.includes(x)}
                onClick={() => setTopics(topics.includes(x) ? topics.filter((y) => y !== x) : [...topics, x])}
              >
                {t(`study.topic.${x}`)}
              </button>
            ))}
          </div>
          <button className="primary" disabled={busy || !drills} onClick={start}>
            {t('study.quiz.start', { n: drills?.quiz_count ?? '' })}
          </button>
        </section>
      )}
      {questions && !finished && (
        <>
          <div className="study-dots" role="img" aria-label={t('study.quiz.progress', { n: index + 1, total: questions.length })}>
            {questions.map((q, i) => (
              <span key={q.id} className={i === index ? 'now' : i > index ? '' : results[i] ? 'right' : 'wrong'} />
            ))}
          </div>
          <Question key={questions[index].id} q={questions[index]} last={index + 1 === questions.length} onDone={onDone} />
        </>
      )}
      {questions && finished && (
        <section className="card study-setup">
          <p className="study-big">{t('study.quiz.done', { correct: results.filter(Boolean).length, total: results.length })}</p>
          {missed.length === 0 ? (
            <p>{t('study.quiz.perfect')}</p>
          ) : (
            <>
              <h4>{t('study.quiz.missed')}</h4>
              <ul>
                {[...new Map(missed.map((q) => [q.lesson_id, q])).values()].map((q) => (
                  <li key={q.lesson_id}><a href={`#/study/${q.lesson_id}`}>{local(q.lesson_title, i18n.language)}</a></li>
                ))}
              </ul>
            </>
          )}
          <div className="study-actions">
            <button className="primary" disabled={busy} onClick={start}>{t('study.quiz.again')}</button>
            <button onClick={() => setQuestions(null)}>{t('study.quiz.topics')}</button>
          </div>
        </section>
      )}
    </div>
  )
}
