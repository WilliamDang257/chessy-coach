import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { useTranslation } from 'react-i18next'
import { Chessboard } from 'react-chessboard'
import { api } from '../api/client'
import type { StudyDrills } from '../api/types'
import { BOARD_THEME } from '../board/theme'
import { errorText } from '../lib/errors'

type Side = 'white' | 'black' | 'random'
const SIDES: Side[] = ['white', 'black', 'random']
const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR'

/** Ô ngẫu nhiên khác ô vừa hỏi. */
function randomSquare(previous: string): string {
  for (;;) {
    const square = 'abcdefgh'[Math.floor(Math.random() * 8)] + String(1 + Math.floor(Math.random() * 8))
    if (square !== previous) return square
  }
}

type Round = { target: string; right: number; missed: string[]; mark: { clicked: string; target: string } | null }
type Result = { right: number; missed: string[]; seconds: number; best: number | null; record: boolean }

/** Tìm tọa độ: đề hiện một ô, bấm đúng ô đó trên bàn cờ không ghi tọa độ trước khi hết giờ. */
export function CoordinatesPage() {
  const { t } = useTranslation()
  const [drills, setDrills] = useState<StudyDrills | null>(null)
  const [picked, setPicked] = useState<number | null>(null)
  const [side, setSide] = useState<Side>('white')
  const [orientation, setOrientation] = useState<'white' | 'black'>('white')
  const [round, setRound] = useState<Round | null>(null)
  const [left, setLeft] = useState(0)
  const [result, setResult] = useState<Result | null>(null)
  const [error, setError] = useState<string | null>(null)
  const current = useRef<Round | null>(null)

  const load = () => api.studyDrills().then(setDrills, (e: unknown) => setError(errorText(t, e)))
  useEffect(() => {
    api.studyDrills().then(setDrills, (e: unknown) => setError(errorText(t, e)))
  }, [t])

  const seconds = picked ?? drills?.coords_seconds[0] ?? 0
  const variant = `${seconds}-${side}`
  const best = drills?.stats.find((s) => s.kind === 'coords' && s.variant === variant)?.best
  const playing = round !== null

  const update = (r: Round | null) => {
    current.current = r
    setRound(r)
  }
  const finish = () => {
    const r = current.current
    if (!r) return
    update(null)
    const done = { right: r.right, missed: r.missed, seconds }
    setResult({ ...done, best: null, record: false })
    api
      .saveDrill({ kind: 'coords', variant, correct: r.right, total: r.right + r.missed.length, seconds })
      .then(
        (x) => {
          setResult({ ...done, best: x.best, record: x.record })
          void load()
        },
        (e: unknown) => setError(errorText(t, e)),
      )
  }
  const onTimeUp = useRef(finish)
  useEffect(() => {
    onTimeUp.current = finish
  })
  useEffect(() => {
    if (!playing) return
    const end = Date.now() + seconds * 1000
    const timer = window.setInterval(() => {
      const ms = end - Date.now()
      setLeft(Math.max(0, ms / 1000))
      if (ms <= 0) onTimeUp.current()
    }, 100)
    return () => window.clearInterval(timer)
  }, [playing, seconds])

  const start = () => {
    setOrientation(side === 'random' ? (Math.random() < 0.5 ? 'white' : 'black') : side)
    setResult(null)
    setLeft(seconds)
    update({ target: randomSquare(''), right: 0, missed: [], mark: null })
  }
  const stop = () => update(null) // dừng giữa chừng: không tính điểm
  const click = (square: string) => {
    const r = current.current
    if (!r) return
    const right = square === r.target
    update({
      target: randomSquare(r.target),
      right: r.right + (right ? 1 : 0),
      missed: right ? r.missed : [...r.missed, r.target],
      mark: { clicked: square, target: r.target },
    })
  }

  const squareStyles: Record<string, CSSProperties> = {}
  if (round?.mark) {
    squareStyles[round.mark.clicked] = { background: 'var(--sq-wrong)' }
    squareStyles[round.mark.target] = { background: 'var(--sq-correct)' }
  }
  const total = result ? result.right + result.missed.length : 0

  return (
    <div className="study">
      <p><a href="#/study">← {t('study.back')}</a></p>
      <h2>{t('study.coords.title')}</h2>
      {error && <p className="error">{error}</p>}
      <div className="review">
        <div className="board-col">
          <div className="board">
            <Chessboard
              options={{
                ...BOARD_THEME,
                id: 'coords',
                position: START,
                boardOrientation: playing || result || side === 'random' ? orientation : side,
                showNotation: !playing,
                allowDragging: false,
                squareStyles,
                onSquareClick: ({ square }) => click(square),
              }}
            />
          </div>
        </div>
        <div className="side-col">
          {round && (
            <section className="card study-coords">
              <p className="muted">{t('study.coords.find')}</p>
              <p className="study-target" role="status">{round.target}</p>
              <progress max={seconds} value={left} aria-label={t('study.coords.left', { n: Math.ceil(left) })} />
              <p>
                <b>{t('study.coords.left', { n: Math.ceil(left) })}</b> · <span className="ok">{t('study.coords.score', { n: round.right })}</span>
                {' · '}
                <span className="muted">{t('study.coords.wrong', { n: round.missed.length })}</span>
              </p>
              <button onClick={stop}>{t('study.coords.stop')}</button>
            </section>
          )}
          {!round && (
            <section className="card study-setup">
              {result ? (
                <div role="status">
                  <p className="study-big">{t('study.coords.done', { correct: result.right, seconds: result.seconds })}</p>
                  {result.record && <p className="ok">{t('study.coords.record')}</p>}
                  {total > 0 && (
                    <p>
                      {t('study.coords.accuracy', {
                        pct: Math.round((result.right / total) * 100),
                        avg: (result.seconds / total).toFixed(1),
                      })}
                    </p>
                  )}
                  {result.missed.length > 0 && (
                    <p>{t('study.coords.missed', { list: [...new Set(result.missed)].join(', ') })}</p>
                  )}
                </div>
              ) : (
                <p>{t('study.coords.about')}</p>
              )}
              <h4>{t('study.coords.time')}</h4>
              <div className="segmented">
                {(drills?.coords_seconds ?? []).map((n) => (
                  <button key={n} aria-pressed={seconds === n} onClick={() => setPicked(n)}>
                    {t('study.coords.seconds', { n })}
                  </button>
                ))}
              </div>
              <h4>{t('study.coords.side')}</h4>
              <div className="segmented">
                {SIDES.map((s) => (
                  <button key={s} aria-pressed={side === s} onClick={() => { setSide(s); setResult(null) }}>
                    {t(`study.coords.${s}`)}
                  </button>
                ))}
              </div>
              <p className="muted small">
                {best === undefined ? t('study.coords.noBest') : t('study.coords.best', { n: best })}
              </p>
              <button className="primary" disabled={!drills} onClick={start}>
                {t(result ? 'study.coords.again' : 'study.coords.start')}
              </button>
            </section>
          )}
        </div>
      </div>
    </div>
  )
}
