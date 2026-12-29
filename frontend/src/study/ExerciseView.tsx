import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { StudyAnswer, StudyAttemptInput, StudyExercise, StudyMove, StudyResult } from '../api/types'
import { errorText } from '../lib/errors'
import { applyUci } from '../lib/puzzle'
import { StudyBoard } from './StudyBoard'
import { local } from './text'

const REPLY_DELAY_MS = 350
const RESULTS: StudyResult[] = ['win', 'draw', 'loss']

type Props = {
  exercise: StudyExercise
  source: 'lesson' | 'review'
  /** Nút sang bài kế tiếp, hiện khi bài đã có kết quả cuối. */
  next: ReactNode
}

/** Đếm lần thử, gợi ý và thời gian; mỗi lượt gửi đi chỉ tính thời gian từ lượt trước. */
function useAttempt(source: 'lesson' | 'review') {
  const [tries, setTries] = useState(1)
  const [hint, setHint] = useState(false)
  const since = useRef<number | null>(null)
  useEffect(() => {
    since.current = Date.now()
  }, [])
  const input = (): StudyAttemptInput => ({
    tries,
    hint,
    source,
    seconds: Math.round((Date.now() - (since.current ?? Date.now())) / 100) / 10,
  })
  const recorded = () => {
    since.current = Date.now()
    setTries((n) => n + 1)
  }
  return { hint, showHint: () => setHint(true), input, recorded }
}

function Header({ exercise, children }: { exercise: StudyExercise; children?: ReactNode }) {
  const { t, i18n } = useTranslation()
  return (
    <>
      <p className="study-prompt">{local(exercise.prompt, i18n.language)}</p>
      {exercise.side && exercise.type !== 'choice' && <p className="muted">{t(`puzzles.toMove.${exercise.side}`)}</p>}
      {children}
    </>
  )
}

function Hint({ exercise, shown, onShow }: { exercise: StudyExercise; shown: boolean; onShow: () => void }) {
  const { t, i18n } = useTranslation()
  if (!exercise.hint) return null
  if (shown) return <p className="notice">{local(exercise.hint, i18n.language)}</p>
  return <button onClick={onShow}>{t('study.hint')}</button>
}

function Explanation({ exercise, text }: { exercise: StudyExercise; text: StudyAnswer['explanation'] }) {
  const { t, i18n } = useTranslation()
  return (
    <>
      {text && <p>{local(text, i18n.language)}</p>}
      {exercise.checked && <p className="muted small">{t(`study.checked.${exercise.checked}`)}</p>}
    </>
  )
}

function Verdict({ score, correct }: { score: number; correct: boolean }) {
  const { t } = useTranslation()
  if (!correct) return <p className="bad">{t('study.wrong')}</p>
  return <p className="ok">{t(score === 1 ? 'study.correct' : 'study.correctRetry')}</p>
}

/** Trắc nghiệm, thắng/hòa/thua và đi một nước đúng. */
function AnswerExercise({ exercise, source, next }: Props) {
  const { t, i18n } = useTranslation()
  const attempt = useAttempt(source)
  const [result, setResult] = useState<StudyAnswer | null>(null)
  const [picked, setPicked] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const done = result?.final ?? false

  const send = (answer: string | null) => {
    if (busy || done) return
    setBusy(true)
    setPicked(answer)
    api
      .studyAnswer(exercise.id, { ...attempt.input(), answer })
      .then(
        (r) => {
          setResult(r)
          setError(null)
          attempt.recorded()
        },
        (e: unknown) => setError(errorText(t, e)),
      )
      .finally(() => setBusy(false))
  }

  const options =
    exercise.type === 'wdl'
      ? RESULTS.map((id) => ({ id: id as string, label: t(`study.result.${id}`) }))
      : (exercise.choices ?? []).map((c) => ({ id: c.id, label: local(c.text, i18n.language) }))
  const solution = result?.solution ?? null
  const isMove = exercise.type === 'move'
  const played = isMove && result?.correct && picked ? picked : null
  const fen = exercise.fen && played ? applyUci(exercise.fen, played) : exercise.fen

  return (
    <div className="review">
      {fen && (
        <StudyBoard
          fen={fen}
          orientation={exercise.side ?? 'white'}
          lastMove={played}
          onMove={isMove && !done && !busy ? send : undefined}
        />
      )}
      <div className="side-col">
        <Header exercise={exercise} />
        {!isMove && (
          <div className="study-choices">
            {options.map((o) => {
              const right = done && solution === o.id
              const wrong = done && picked === o.id && !right
              return (
                <button
                  key={o.id}
                  className={right ? 'right' : wrong ? 'wrong' : ''}
                  aria-pressed={picked === o.id}
                  disabled={busy || done}
                  onClick={() => send(o.id)}
                >
                  {o.label}
                  {right && ' ✓'}
                  {wrong && ' ✗'}
                </button>
              )
            })}
          </div>
        )}
        {result && !done && <p className="bad" role="status">{t('study.tryAgain')}</p>}
        {result && done && (
          <div role="status">
            {picked !== null && <Verdict score={result.score} correct={result.correct} />}
            {Array.isArray(solution) && <p>{t('study.solution', { answer: solution.map((m) => m.san).join(', ') })}</p>}
            <Explanation exercise={exercise} text={result.explanation} />
          </div>
        )}
        {error && <p className="error">{error}</p>}
        <div className="study-actions">
          {!done && <Hint exercise={exercise} shown={attempt.hint} onShow={attempt.showHint} />}
          {!done && <button disabled={busy} onClick={() => send(null)}>{t('study.reveal')}</button>}
          {done && next}
        </div>
      </div>
    </div>
  )
}

/** Chơi hết thế cờ với máy, hoặc đi lại một biến khai cuộc: mỗi nước được backend chấm ngay. */
function PlayExercise({ exercise, source, next }: Props) {
  const { t, i18n } = useTranslation()
  const attempt = useAttempt(source)
  const lead = exercise.lead ?? []
  const startFen = lead.reduce(applyUci, exercise.fen ?? '')
  const [moves, setMoves] = useState<string[]>(lead)
  const [fen, setFen] = useState(startFen)
  const [step, setStep] = useState<StudyMove | null>(null)
  const [revealed, setRevealed] = useState<StudyAnswer | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const timer = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(timer.current), [])

  const done = step?.status === 'done' || revealed !== null
  // Hết nước hoặc lặp thế cờ thì đi lại một nước không cứu được: phải chơi lại từ đầu.
  const stuck = step?.status === 'failed' && (step.reason === 'too_slow' || step.reason === 'repetition')

  const play = (uci: string) => {
    if (busy || done || stuck) return
    const before = fen
    const after = applyUci(fen, uci)
    setBusy(true)
    setFen(after)
    api.studyMove(exercise.id, { ...attempt.input(), moves, move: uci }).then(
      (r) => {
        setStep(r)
        setError(null)
        if (r.score !== undefined) attempt.recorded()
        if (r.status === 'failed' || r.status === 'other_theory') {
          setFen(before)
          setBusy(false)
          return
        }
        const reply = r.reply
        setMoves([...moves, uci, ...(reply ? [reply.uci] : [])])
        if (!reply) {
          setBusy(false)
          return
        }
        timer.current = window.setTimeout(() => {
          setFen(applyUci(after, reply.uci))
          setBusy(false)
        }, REPLY_DELAY_MS)
      },
      (e: unknown) => {
        setFen(before)
        setBusy(false)
        setError(errorText(t, e))
      },
    )
  }

  const restart = () => {
    setMoves(lead)
    setFen(startFen)
    setStep(null)
  }
  const reveal = () => {
    api.studyAnswer(exercise.id, { ...attempt.input(), answer: null }).then(
      (r) => {
        setRevealed(r)
        attempt.recorded()
      },
      (e: unknown) => setError(errorText(t, e)),
    )
  }

  return (
    <div className="review">
      <StudyBoard
        fen={fen}
        orientation={exercise.side ?? 'white'}
        lastMove={moves.at(-1) ?? null}
        onMove={busy || done || stuck ? undefined : play}
      />
      <div className="side-col">
        <Header exercise={exercise}>
          <p className="muted">
            {exercise.type === 'line'
              ? t('study.line', { name: exercise.name, n: exercise.user_moves })
              : t(`study.goal.${exercise.finish}`, { n: exercise.max_moves })}
          </p>
        </Header>
        <div role="status">
          {step?.status === 'continue' && <p className="muted">{t(busy ? 'study.waiting' : 'study.yourTurn')}</p>}
          {step?.notes.map((n) => <p key={n.en}>{local(n, i18n.language)}</p>)}
          {step?.status === 'other_theory' && <p className="notice">{t('study.otherTheory', { move: step.move_san })}</p>}
          {step?.status === 'failed' && !revealed && (
            <>
              <p className="bad">{t(`study.failed.${step.reason}`, { move: step.move_san })}</p>
              {step.good_moves.length > 0 && <p>{t('study.goodMoves', { moves: step.good_moves.join(', ') })}</p>}
            </>
          )}
          {step?.method === 'engine' && <p className="notice">{t('study.byEngine')}</p>}
          {step?.status === 'done' && (
            <>
              <Verdict score={step.score ?? 1} correct />
              <Explanation exercise={exercise} text={step.explanation} />
            </>
          )}
          {revealed && (
            <>
              {typeof revealed.solution === 'string' && <p>{t('study.solution', { answer: revealed.solution })}</p>}
              <Explanation exercise={exercise} text={revealed.explanation} />
            </>
          )}
        </div>
        {error && <p className="error">{error}</p>}
        <div className="study-actions">
          {!done && <Hint exercise={exercise} shown={attempt.hint} onShow={attempt.showHint} />}
          {!done && step && <button disabled={busy} onClick={restart}>{t('study.restart')}</button>}
          {!done && <button disabled={busy} onClick={reveal}>{t('study.reveal')}</button>}
          {done && next}
        </div>
      </div>
    </div>
  )
}

export function ExerciseView(props: Props) {
  const play = props.exercise.type === 'playout' || props.exercise.type === 'line'
  return play ? <PlayExercise {...props} /> : <AnswerExercise {...props} />
}
