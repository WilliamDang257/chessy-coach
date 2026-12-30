import { useCallback, useEffect, useRef, useState } from 'react'
import { Chessboard } from 'react-chessboard'
import { BOARD_THEME } from '../board/theme'
import { useClickMove } from '../board/useClickMove'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { CardAnswer, DueCards, ReviewCard } from '../api/types'
import { errorText } from '../lib/errors'
import { moveNumberLabel, uciSquares } from '../lib/game'
import { applyReply, playMove, type PuzzleProgress } from '../lib/puzzle'
import { Stat } from '../lib/Stat'
import { DrillBoard } from './DrillBoard'

const REPLY_DELAY_MS = 350

function localTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: 'short', timeStyle: 'short' })
}
type Grade = 'hard' | 'good' | 'easy'

function CardPrompt({ card }: { card: ReviewCard }) {
  const { t } = useTranslation()
  if (card.game) {
    const g = card.game
    return (
      <p>
        {t('review.fromGame', {
          white: g.white ?? '?',
          black: g.black ?? '?',
          date: g.played_at.slice(0, 10),
          move: `${moveNumberLabel(g.ply)} ${g.played_san}`,
        })}{' '}
        <a href={`#/games/${g.game_id}`}>{t('review.openGame')}</a>
      </p>
    )
  }
  if (card.puzzle) return <p>{t('review.fromPuzzle', { rating: card.puzzle.rating })}</p>
  return null
}

/** Một thẻ: đi nước (hoặc cả lời giải với thẻ puzzle); đúng thì chọn mức Khó/Được/Dễ, sai ghi Again ngay. */
function CardBoard({ card, onDone }: { card: ReviewCard; onDone: (answer: CardAnswer) => void }) {
  const { t } = useTranslation()
  const [progress, setProgress] = useState<PuzzleProgress>({
    fen: card.fen,
    step: 0,
    status: 'playing',
    lastMove: null,
  })
  const [revealed, setRevealed] = useState(false)
  const [started] = useState(() => Date.now())
  const [error, setError] = useState<string | null>(null)
  const sent = useRef(false)
  const solution = { solution: card.answer }

  const send = (correct: boolean, rating?: Grade) => {
    if (sent.current) return
    sent.current = true
    const seconds = Math.round((Date.now() - started) / 100) / 10
    api.answerCard(card.id, { correct, rating, seconds }).then(onDone, (e: unknown) => {
      sent.current = false
      setError(errorText(t, e))
    })
  }

  const onPieceDrop = ({ sourceSquare, targetSquare }: { sourceSquare: string; targetSquare: string | null }) => {
    if (progress.status !== 'playing' || revealed || !targetSquare) return false
    const move = playMove(solution, progress, sourceSquare, targetSquare)
    if (move.outcome === 'illegal') return false
    setProgress(move.progress)
    if (move.outcome === 'wrong') return false
    if (move.reply) {
      const reply = move.reply
      window.setTimeout(() => setProgress((p) => applyReply(p, reply)), REPLY_DELAY_MS)
    }
    return true
  }

  const click = useClickMove(progress.fen, progress.status === 'playing' && !revealed, onPieceDrop)
  const failed = progress.status === 'failed' || revealed
  const arrows: { startSquare: string; endSquare: string; color: string }[] = []
  if (failed && progress.step < card.answer.length) {
    const { from, to } = uciSquares(card.answer[progress.step])
    arrows.push({ startSquare: from, endSquare: to, color: 'rgba(0,128,0,0.9)' })
  }

  return (
    <div className="review">
      <div className="board-col">
        <div className="board">
          <Chessboard
            options={{
              ...BOARD_THEME,
              id: 'review-card',
              position: progress.fen,
              boardOrientation: card.to_move,
              arrows,
              squareStyles: click.squareStyles,
              allowDragging: progress.status === 'playing' && !revealed,
              onPieceDrop: click.onPieceDrop,
              onSquareClick: click.onSquareClick,
              onPieceDrag: click.onPieceDrag,
            }}
          />
        </div>
      </div>
      <div className="side-col">
        <section className="card">
          <p className="study-card-tags">
            <span className="pill"><span className={`piece-${card.to_move}`} />{t(`puzzles.toMove.${card.to_move}`)}</span>
            <span className="pill">{t(`review.kind.${card.kind}`)}</span>
            {card.lapses > 0 && <span className="pill">{t('review.lapses', { count: card.lapses })}</span>}
          </p>
          <CardPrompt card={card} />
          {progress.status === 'playing' && !revealed && (
            <>
              <p className="study-prompt">{t('review.find')}</p>
              <button onClick={() => setRevealed(true)}>{t('puzzles.reveal')}</button>
            </>
          )}
          {progress.status === 'solved' && (
            <>
              <p className="study-prompt ok" role="status">{t('puzzles.solved')}</p>
              <p className="muted small">{t('review.gradeHint')}</p>
              <div className="study-actions">
                <button onClick={() => send(true, 'hard')}>{t('review.grade.hard')}</button>
                <button className="primary" onClick={() => send(true, 'good')}>{t('review.grade.good')}</button>
                <button onClick={() => send(true, 'easy')}>{t('review.grade.easy')}</button>
              </div>
            </>
          )}
          {failed && (
            <>
              {progress.status === 'failed' && <p className="study-prompt bad" role="status">{t('puzzles.failed')}</p>}
              <p>
                {t('puzzles.solution')} <strong>{card.answer_san.join(' ')}</strong>
              </p>
              <button className="primary" onClick={() => send(false)}>{t('review.next')}</button>
            </>
          )}
          {error && <p className="error">{error}</p>}
        </section>
      </div>
    </div>
  )
}

export function ReviewPage() {
  const { t } = useTranslation()
  const [due, setDue] = useState<DueCards | null>(null)
  const [last, setLast] = useState<CardAnswer | null>(null)
  const [reviewed, setReviewed] = useState<boolean[]>([])
  const [error, setError] = useState<string | null>(null)
  // Chế độ luyện tư duy cho thẻ sai lầm: mặc định bật với phong cách "ít mà sâu".
  const [drill, setDrill] = useState(false)

  useEffect(() => {
    api.settings().then((s) => setDrill(s.coach_prefs?.training_style === 'deep'), () => {})
  }, [])

  const load = useCallback(() => {
    api.dueCards().then(setDue, (e: unknown) => setError(errorText(t, e)))
  }, [t])

  useEffect(() => {
    load()
  }, [load])

  if (error) return <p className="error">{error}</p>
  if (!due) return <p className="muted">{t('common.loading')}</p>

  const card = due.cards[0]
  const done = (answer: CardAnswer) => {
    setLast(answer)
    setReviewed((r) => [...r, answer.rating !== 'again'])
    if (due.cards.length > 1) setDue({ ...due, due_count: due.due_count - 1, cards: due.cards.slice(1) })
    else load()
  }

  return (
    <div className="review-page">
      <header className="page-head">
        <h2>{t('review.title')}</h2>
        <p className="muted">{t('review.intro')}</p>
      </header>
      <div className="stats">
        <Stat value={due.due_count} label={t('review.stats.due')} tone={due.due_count > 0 ? 'accent' : undefined} />
        <Stat value={`${reviewed.filter(Boolean).length}/${reviewed.length}`} label={t('review.stats.session')} />
        <Stat value={due.new_waiting} label={t('review.stats.waiting')} />
        <Stat value={due.total} label={t('review.stats.total')} />
      </div>
      {card && (
        <div className="review-bar">
          <div className="segmented" role="group" aria-label={t('review.mode')}>
            <button aria-pressed={!drill} onClick={() => setDrill(false)}>{t('review.modeMove')}</button>
            <button aria-pressed={drill} onClick={() => setDrill(true)}>{t('review.modeDrill')}</button>
          </div>
          <span className="muted small">{t(drill ? 'review.modeDrillHint' : 'review.modeMoveHint')}</span>
        </div>
      )}
      {(due.due_count > 0 || reviewed.length > 0) && (
        <progress
          className="review-progress"
          max={reviewed.length + due.due_count}
          value={reviewed.length}
          aria-label={t('review.counts', { due: due.due_count, total: due.total })}
        />
      )}
      {last && <p className="muted small">{t('review.nextDue', { date: localTime(last.due) })}</p>}
      {card ? (
        drill && card.kind === 'mistake' ? (
          <DrillBoard key={`drill-${card.id}`} card={card} onDone={done} />
        ) : (
          <CardBoard key={card.id} card={card} onDone={done} />
        )
      ) : (
        <div className="empty">
          <p>
            {due.total === 0
              ? t('review.empty')
              : t('review.allDone', { date: due.next_due ? localTime(due.next_due) : '-' })}
          </p>
          <a className="button primary" href={due.total === 0 ? '#/games' : '#/puzzles'}>
            {t(due.total === 0 ? 'nav.games' : 'nav.puzzles')}
          </a>
          <a className="button" href="#/study">{t('nav.study')}</a>
        </div>
      )}
      {due.new_waiting > 0 && <p className="muted small review-note">{t('review.waiting')}</p>}
    </div>
  )
}
