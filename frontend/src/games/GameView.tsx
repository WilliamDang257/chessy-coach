import { useCallback, useEffect, useMemo, useState } from 'react'
import { Chessboard } from 'react-chessboard'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { GameDetail, Mistake, MoveAnalysis, Score } from '../api/types'
import { AnalysisPanel } from '../analysis/AnalysisPanel'
import { ExplainPanel } from '../analysis/ExplainPanel'
import { useLiveAnalysis } from '../analysis/useLiveAnalysis'
import { EvalBar } from '../board/EvalBar'
import { CoachPanel } from './CoachPanel'
import { MindsetFeedback } from './MindsetFeedback'
import { toWhite } from '../lib/evaluation'
import { checkRetryMove, commentParams, fenAt, moveNumberLabel, uciSquares } from '../lib/game'
import { errorText } from '../lib/errors'
import { analysisStatusText } from '../lib/status'
import { Icon } from '../lib/icons'

type Arrow = { startSquare: string; endSquare: string; color: string }
type Retry = { ply: number; feedback: { kind: 'correct' | 'wrong'; san: string } | null; revealed: boolean }

const BAD = new Set(['inaccuracy', 'mistake', 'blunder'])

/** Nút “Thêm vào thẻ ôn” cho một nước của người dùng (thẻ đã có thì giữ lịch ôn). */
function AddCardButton({ gameId, ply }: { gameId: number; ply: number }) {
  const { t } = useTranslation()
  const [message, setMessage] = useState<string | null>(null)
  const add = () =>
    api.addCard(gameId, ply).then(
      (r) => setMessage(t('review.cardAdded', { id: r.card_id })),
      (e: unknown) => setMessage(errorText(t, e)),
    )
  return (
    <p className="add-card">
      <button className="sm" onClick={() => void add()}>{t('review.addCard')}</button>
      {message && <span className="muted"> {message}</span>}
    </p>
  )
}

export function GameView({ id, initialPly = 0 }: { id: number; initialPly?: number }) {
  const { t } = useTranslation()
  const [game, setGame] = useState<GameDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [ply, setPly] = useState(initialPly)
  const [flipped, setFlipped] = useState(false)
  const [live, setLive] = useState(false)
  const [retry, setRetry] = useState<Retry | null>(null)

  const load = useCallback(() => {
    api.game(id).then(setGame, (e: unknown) => setError(errorText(t, e)))
  }, [id, t])

  // Mở ván chưa phân tích (hoặc đang xếp hàng sau nhiều ván khác): xếp phân tích với ưu tiên của người dùng.
  useEffect(() => {
    let cancelled = false
    api.game(id).then(
      async (g) => {
        if (cancelled) return
        setGame(g)
        if (g.analysis_status === 'none' || g.analysis_status === 'pending') {
          await api.reanalyze(id).catch(() => {})
          if (!cancelled) load()
        }
      },
      (e: unknown) => !cancelled && setError(errorText(t, e)),
    )
    return () => {
      cancelled = true
    }
  }, [id, t, load])

  // Ván đang chờ/đang phân tích: hỏi lại định kỳ cho tới khi xong.
  const waiting = game !== null && (game.analysis_status === 'pending' || game.analysis_status === 'running')
  const running = game?.analysis_status === 'running'
  useEffect(() => {
    if (!waiting) return
    const timer = window.setInterval(load, running ? 3000 : 5000)
    return () => window.clearInterval(timer)
  }, [waiting, running, load])

  const total = game?.moves.length ?? 0
  const byPly = useMemo(() => new Map((game?.analysis ?? []).map((a) => [a.ply, a])), [game])
  const mistakeByPly = useMemo(() => new Map((game?.mistakes ?? []).map((m) => [m.ply, m])), [game])

  const boardFen = game ? fenAt(game, retry ? retry.ply - 1 : ply) : null
  const liveState = useLiveAnalysis(live && boardFen ? boardFen : null)

  // Báo cho backend thế cờ đang xem (để coach biết ngữ cảnh); bỏ qua lỗi.
  useEffect(() => {
    if (!game || !boardFen) return
    const timer = window.setTimeout(() => {
      api.setView({ kind: 'game', ref_id: String(game.id), ply: retry ? retry.ply - 1 : ply, fen: boardFen }).catch(() => {})
    }, 300)
    return () => window.clearTimeout(timer)
  }, [game, boardFen, ply, retry])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (retry || (e.target instanceof HTMLElement && ['INPUT', 'TEXTAREA'].includes(e.target.tagName))) return
      if (e.key === 'ArrowLeft') setPly((p) => Math.max(0, p - 1))
      else if (e.key === 'ArrowRight') setPly((p) => Math.min(total, p + 1))
      else if (e.key === 'Home') setPly(0)
      else if (e.key === 'End') setPly(total)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [total, retry])

  if (error) return <p className="error">{error}</p>
  if (!game || !boardFen) return <p className="muted">{t('common.loading')}</p>

  const current: MoveAnalysis | undefined = byPly.get(ply)
  const currentMistake: Mistake | undefined = mistakeByPly.get(ply)
  const retryAnalysis = retry ? byPly.get(retry.ply) : undefined

  let evalScore: Score | null = null
  if (live && liveState.status === 'lines' && liveState.lines[0]) evalScore = liveState.lines[0]
  else if (current) evalScore = toWhite(current.eval_after, game.color)
  else if (ply === 0) evalScore = { cp: 0, mate: null }

  const arrows: Arrow[] = []
  if (live && liveState.status === 'lines') {
    liveState.lines.forEach((l, i) => {
      if (!l.pv_uci[0]) return
      const { from, to } = uciSquares(l.pv_uci[0])
      arrows.push({ startSquare: from, endSquare: to, color: i === 0 ? 'rgba(0,128,0,0.8)' : 'rgba(0,90,200,0.5)' })
    })
  }
  if (retry?.revealed && retryAnalysis) {
    const { from, to } = uciSquares(retryAnalysis.best_uci)
    arrows.push({ startSquare: from, endSquare: to, color: 'rgba(0,128,0,0.9)' })
  }

  const squareStyles: Record<string, React.CSSProperties> = {}
  if (!retry && ply > 0) {
    const { from, to } = uciSquares(game.moves[ply - 1].uci)
    squareStyles[from] = squareStyles[to] = { background: 'rgba(255,214,0,0.4)' }
  }

  const orientation = flipped ? (game.color === 'white' ? 'black' : 'white') : game.color

  const onPieceDrop = ({ sourceSquare, targetSquare }: { sourceSquare: string; targetSquare: string | null }) => {
    if (!retry || !retryAnalysis || !targetSquare) return false
    const outcome = checkRetryMove(boardFen, sourceSquare, targetSquare, retryAnalysis)
    if (outcome.kind === 'illegal') return false
    setRetry({ ...retry, feedback: { kind: outcome.kind, san: outcome.san } })
    return false // giữ nguyên thế cờ để người dùng thử tiếp
  }

  const startRetry = (p: number) => {
    setPly(p)
    setRetry({ ply: p, feedback: null, revealed: false })
  }

  return (
    <div className="game-view">
      <div className="toolbar">
        <a href="#/games" className="button ghost icon-only" aria-label={t('game.back')} title={t('game.back')}>
          <Icon name="back" />
        </a>
        <span className="title">
          {game.white_name ?? '?'} – {game.black_name ?? '?'}{' '}
          <span className={`result-${game.result}`}>· {t(`result.${game.result}`)}</span>{' '}
          <span className="muted">· {game.played_at.slice(0, 10)}</span>
        </span>
        <button className="ghost" onClick={() => api.reanalyze(game.id).then(load, (e: unknown) => setError(errorText(t, e)))}>
          <Icon name="refresh" size={16} /> {t('game.reanalyze')}
        </button>
        <button className="ghost" onClick={() => setFlipped((f) => !f)}>
          <Icon name="flip" size={16} /> {t('game.flip')}
        </button>
        <button className="toggle" aria-pressed={live} onClick={() => setLive((l) => !l)}>
          <Icon name="engine" size={16} /> {live ? t('analysis.hide') : t('analysis.show')}
        </button>
      </div>

      <div className="review">
        <div className="board-col">
          <div className="board-wrap">
            <EvalBar score={evalScore} orientation={orientation} />
            <div className="board">
              <Chessboard
                options={{
                  id: 'review',
                  position: boardFen,
                  boardOrientation: orientation,
                  arrows,
                  squareStyles,
                  allowDragging: retry !== null,
                  onPieceDrop,
                }}
              />
            </div>
          </div>
          <div className="nav-buttons">
            <button aria-label={t('game.start')} disabled={!!retry} onClick={() => setPly(0)}>⏮</button>
            <button aria-label={t('game.prevMove')} disabled={!!retry} onClick={() => setPly((p) => Math.max(0, p - 1))}>◀</button>
            <button aria-label={t('game.nextMove')} disabled={!!retry} onClick={() => setPly((p) => Math.min(total, p + 1))}>▶</button>
            <button aria-label={t('game.end')} disabled={!!retry} onClick={() => setPly(total)}>⏭</button>
          </div>
          {live && <AnalysisPanel state={liveState} />}
        </div>

        <div className="side-col">
          {game.analysis_status === 'none' && <p className="muted">{t('game.queuing')}</p>}
          {game.analysis_status !== 'done' && game.analysis_status !== 'none' && (
            <p className="muted">
              {t('game.notAnalyzed')} ({analysisStatusText(t, game)})
            </p>
          )}
          {game.opening_name && (
            <p className="opening">
              {game.eco} {game.opening_name}
              {game.left_theory_ply !== null && <> · {t('game.leftTheory', { move: moveNumberLabel(game.left_theory_ply) })}</>}
            </p>
          )}

          {retry && retryAnalysis ? (
            <section className="retry">
              <p>{t('retry.prompt')}</p>
              {retry.feedback?.kind === 'correct' && <p className="ok">{t('retry.correct', { best: retryAnalysis.best_san })}</p>}
              {retry.feedback?.kind === 'wrong' && <p className="bad">{t('retry.wrong', { move: retry.feedback.san })}</p>}
              {retry.revealed && <p>{retryAnalysis.best_san}</p>}
              <button onClick={() => setRetry({ ...retry, revealed: true })}>{t('retry.reveal')}</button>{' '}
              <button onClick={() => setRetry(null)}>{t('retry.exit')}</button>
            </section>
          ) : (
            currentMistake && (
              <section className={`comment kind-${currentMistake.kind}`}>
                <p>{t(currentMistake.comment.template, commentParams(currentMistake.comment))}</p>
                <button className="primary sm" onClick={() => startRetry(currentMistake.ply)}>{t('retry.button')}</button>
              </section>
            )
          )}

          {!retry && current?.is_user_move && <AddCardButton key={ply} gameId={game.id} ply={ply} />}
          {!retry && ply > 0 && <ExplainPanel gameId={game.id} ply={ply} userIsWhite={game.color === 'white'} onRetry={startRetry} />}

          <ol className="move-list">
            {game.moves.map((m) => {
              const a = byPly.get(m.ply)
              const badge = a?.is_user_move ? (a.missed_tactic ? 'missed_tactic' : BAD.has(a.class) ? a.class : null) : null
              return (
                <li key={m.ply} className={m.ply % 2 === 1 ? 'white-move' : 'black-move'}>
                  {m.ply % 2 === 1 && <span className="num">{Math.ceil(m.ply / 2)}.</span>}
                  <button
                    className={`move ${m.ply === ply ? 'current' : ''} ${badge ? `badge-${badge}` : ''}`}
                    disabled={!!retry}
                    onClick={() => setPly(m.ply)}
                    title={badge ? t(`class.${badge}`) : undefined}
                  >
                    {m.san}
                  </button>
                </li>
              )
            })}
          </ol>

          <section className="mistakes">
            <h3>{t('game.mistakes')}</h3>
            {game.mistakes.length === 0 ? (
              <p className="muted">{t('game.noMistakes')}</p>
            ) : (
              <ul>
                {game.mistakes.map((m) => (
                  <li key={m.id}>
                    <button className={`link badge-${m.kind}`} onClick={() => { setRetry(null); setPly(m.ply) }}>
                      {moveNumberLabel(m.ply)} {game.moves[m.ply - 1]?.san} — {t(`class.${m.kind}`)} ({t(`game.phase.${m.phase}`)})
                      {m.motif && <span className="motif"> · {t(`motif.${m.motif}`)}</span>}
                    </button>
                    <MindsetFeedback mistake={m} />
                  </li>
                ))}
              </ul>
            )}
          </section>

          <CoachPanel
            gameId={game.id}
            analyzed={game.analysis_status === 'done'}
            ply={ply}
            moveLabel={ply > 0 ? `${moveNumberLabel(ply)} ${game.moves[ply - 1].san}` : undefined}
            onJump={(p) => {
              setRetry(null)
              setPly(Math.min(p, total))
            }}
          />
        </div>
      </div>
    </div>
  )
}
