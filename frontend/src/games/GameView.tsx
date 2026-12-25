import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Chessboard } from 'react-chessboard'
import { BOARD_THEME } from '../board/theme'
import { useClickMove } from '../board/useClickMove'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { GameDetail, MoveNote, Mistake, MoveAnalysis, Score } from '../api/types'
import { AnalysisPanel } from '../analysis/AnalysisPanel'
import { ExplainPanel, MoveLine, type LinePick } from '../analysis/ExplainPanel'
import { useLiveAnalysis } from '../analysis/useLiveAnalysis'
import { BoardResizer } from '../board/BoardResizer'
import { EvalBar } from '../board/EvalBar'
import { WinChart, type WinPoint } from '../board/WinChart'
import { BookmarkControl } from './BookmarkControl'
import { CoachPanel } from './CoachPanel'
import { MindsetFeedback } from './MindsetFeedback'
import { MoveNotePanel } from './MoveNotePanel'
import { toWhite } from '../lib/evaluation'
import { checkRetryMove, commentParams, fenAt, moveNumberLabel, playLine, uciSquares } from '../lib/game'
import { errorText } from '../lib/errors'
import { analysisStatusText } from '../lib/status'
import { Icon } from '../lib/icons'
import { saveUiPrefs, useUiPrefs } from '../lib/uiPrefs'

type Arrow = { startSquare: string; endSquare: string; color: string }
type RetryFeedback = { kind: 'correct' | 'wrong'; san: string; uci: string; fen: string }
/** `shown`: nước vừa thử đang hiện trên bàn (nước sai tự trả về thế cũ sau RETRY_UNDO_MS). */
type Retry = { ply: number; feedback: RetryFeedback | null; shown: boolean; revealed: boolean }

const RETRY_UNDO_MS = 1200
/** Cuộn chuột trên bàn: tối thiểu giữa hai lần chuyển nước (ms). */
const WHEEL_STEP_MS = 70

const BAD = new Set(['inaccuracy', 'mistake', 'blunder'])

/** Nhãn lỗi của nước người dùng (hiện ở danh sách nước và biểu đồ tỷ lệ thắng). */
function moveBadge(a: MoveAnalysis | undefined): string | null {
  if (!a?.is_user_move) return null
  return a.missed_tactic ? 'missed_tactic' : BAD.has(a.class) ? a.class : null
}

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
  /** Cỡ bàn trong lúc kéo; thả ra thì lưu vào cài đặt. */
  const savedScale = useUiPrefs().board_scale
  const [dragScale, setDragScale] = useState<number | null>(null)
  const boardScale = dragScale ?? savedScale
  const [retry, setRetry] = useState<Retry | null>(null)
  const [notes, setNotes] = useState<Map<number, MoveNote>>(new Map())
  /** Nước đang xem trong một biến của phần giải thích (gắn với `ply`; đổi nước là thoát). */
  const total = game?.moves.length ?? 0
  const [linePick, setLinePick] = useState<(LinePick & { ply: number }) | null>(null)
  if (linePick && (linePick.ply !== ply || retry)) setLinePick(null)

  useEffect(() => {
    let cancelled = false
    api.moveNotes(id).then(
      (list) => !cancelled && setNotes(new Map(list.map((n) => [n.ply, n]))),
      () => {},
    )
    return () => {
      cancelled = true
    }
  }, [id])
  const onNoteSaved = (p: number, note: MoveNote | null) =>
    setNotes((prev) => {
      const next = new Map(prev)
      if (note) next.set(p, note)
      else next.delete(p)
      return next
    })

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

  const byPly = useMemo(() => new Map((game?.analysis ?? []).map((a) => [a.ply, a])), [game])
  const mistakeByPly = useMemo(() => new Map((game?.mistakes ?? []).map((m) => [m.ply, m])), [game])
  const winPoints = useMemo<WinPoint[]>(() => {
    if (!game) return []
    const start: WinPoint = { ply: 0, label: '', white: { cp: 0, mate: null }, badge: null }
    return [
      start,
      ...game.moves.map((m) => {
        const a = byPly.get(m.ply)
        return {
          ply: m.ply,
          label: `${moveNumberLabel(m.ply)} ${m.san}`,
          white: a ? toWhite(a.eval_after, game.color) : null,
          badge: moveBadge(a),
        }
      }),
    ]
  }, [game, byPly])

  const baseFen = game ? fenAt(game, retry ? retry.ply - 1 : ply) : null
  const preview = useMemo(
    () => (game && linePick ? playLine(fenAt(game, linePick.from === 'before' ? linePick.ply - 1 : linePick.ply), linePick.san, linePick.index) : null),
    [game, linePick],
  )
  const previewing = preview !== null
  const boardFen = retry?.shown && retry.feedback ? retry.feedback.fen : (preview?.fen ?? baseFen)
  /** Bước tới/lùi: trong biến đang xem (lùi qua nước đầu là về ván), không thì theo ván. */
  const step = useCallback(
    (dir: 1 | -1) => {
      if (previewing) {
        setLinePick((p) => (!p ? p : dir < 0 && p.index === 0 ? null : { ...p, index: Math.min(p.san.length - 1, p.index + dir) }))
      } else setPly((p) => Math.max(0, Math.min(total, p + dir)))
    },
    [previewing, total],
  )
  const liveState = useLiveAnalysis(live && boardFen ? boardFen : null)

  // Nước sai: để người dùng thấy quân đã đi rồi trả về thế cũ để thử tiếp.
  const undoWrong = retry?.shown && retry.feedback?.kind === 'wrong'
  useEffect(() => {
    if (!undoWrong) return
    const timer = window.setTimeout(() => setRetry((r) => (r ? { ...r, shown: false } : r)), RETRY_UNDO_MS)
    return () => window.clearTimeout(timer)
  }, [undoWrong, retry?.feedback])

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
      if (e.key === 'ArrowLeft') step(-1)
      else if (e.key === 'ArrowRight') step(1)
      else if (e.key === 'Escape') setLinePick(null)
      else if (e.key === 'Home') setPly(0)
      else if (e.key === 'End') setPly(total)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [total, retry, step])

  const retryAnalysis = retry ? byPly.get(retry.ply) : undefined
  // Thả quân: chấm nước tại thế trước nước sai (không phải thế đang hiện), rồi hiện nước vừa đi trên bàn.
  const onPieceDrop = ({ sourceSquare, targetSquare }: { sourceSquare: string; targetSquare: string | null }) => {
    if (!retry || !retryAnalysis || !targetSquare || !baseFen) return false
    const outcome = checkRetryMove(baseFen, sourceSquare, targetSquare, retryAnalysis)
    if (outcome.kind === 'illegal') return false
    setRetry({ ...retry, feedback: outcome, shown: true })
    return true
  }
  const click = useClickMove(baseFen ?? '', retry !== null && !retry.shown, onPieceDrop)

  // Cuộn chuột trên bàn cờ để đi tới/lùi nước (không áp dụng khi đang thử lại).
  const boardRef = useRef<HTMLDivElement>(null)
  const wheelAt = useRef(0)
  const hasBoard = game !== null
  useEffect(() => {
    const el = boardRef.current
    if (!el || retry) return
    const onWheel = (e: WheelEvent) => {
      if (e.deltaY === 0) return
      e.preventDefault()
      const now = performance.now()
      if (now - wheelAt.current < WHEEL_STEP_MS) return
      wheelAt.current = now
      step(e.deltaY > 0 ? 1 : -1)
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [hasBoard, retry, step])

  // Giữ nước đang xem trong tầm nhìn của danh sách nước (chỉ cuộn danh sách, không cuộn cả cột).
  const moveListRef = useRef<HTMLOListElement>(null)
  useEffect(() => {
    const list = moveListRef.current
    if (!list) return
    const reveal = () => {
      const item = list.querySelector<HTMLElement>('.move.current')
      if (!item) {
        if (ply === 0) list.scrollTop = 0
        return
      }
      const top = item.offsetTop - list.offsetTop
      if (top < list.scrollTop) list.scrollTop = top - 6
      else if (top + item.offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = top + item.offsetHeight - list.clientHeight + 6
    }
    reveal()
    // Danh sách đổi chiều cao (bật engine, đổi cỡ cửa sổ) cũng phải thấy nước đang xem.
    const observer = new ResizeObserver(reveal)
    observer.observe(list)
    return () => observer.disconnect()
  }, [ply, hasBoard])

  if (error) return <p className="error">{error}</p>
  if (!game || !boardFen) return <p className="muted">{t('common.loading')}</p>

  const current: MoveAnalysis | undefined = byPly.get(ply)
  const currentMistake: Mistake | undefined = mistakeByPly.get(ply)

  let evalScore: Score | null = null
  if (live && liveState.status === 'lines' && liveState.lines[0]) evalScore = liveState.lines[0]
  else if (previewing) evalScore = null // đánh giá đã lưu là của thế trong ván, không phải của biến đang xem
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
  if (!retry && (preview || ply > 0)) {
    const { from, to } = uciSquares(preview ? preview.uci : game.moves[ply - 1].uci)
    squareStyles[from] = squareStyles[to] = { background: 'var(--sq-last-move)' }
  }
  if (retry?.shown && retry.feedback) {
    const { from, to } = uciSquares(retry.feedback.uci)
    const background = retry.feedback.kind === 'correct' ? 'var(--sq-correct)' : 'var(--sq-wrong)'
    squareStyles[from] = squareStyles[to] = { background }
  }
  Object.assign(squareStyles, click.squareStyles)

  const orientation = flipped ? (game.color === 'white' ? 'black' : 'white') : game.color

  const startRetry = (p: number) => {
    setPly(p)
    setRetry({ ply: p, feedback: null, shown: false, revealed: false })
  }
  const retrySolved = retry?.shown === true && retry.feedback?.kind === 'correct'

  return (
    <div className="game-view">
      <div className="toolbar">
        <a href="#/games" className="button ghost icon-only" aria-label={t('game.back')} title={t('game.back')}>
          <Icon name="back" />
        </a>
        <span className="title">
          {game.white_name ?? '?'} – {game.black_name ?? '?'}{' '}
          <span className={`result-${game.result}`}>· {t(`result.${game.result}`)}</span>{' '}
          <span className="muted">· {game.played_at.slice(0, 10)} · {t('game.gameId', { id: game.id })}</span>
        </span>
        <BookmarkControl
          gameId={game.id}
          bookmark={game.bookmark}
          onChange={(b) => setGame((g) => (g ? { ...g, bookmark: b } : g))}
        />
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
        <div className="board-col" style={{ '--board-scale': boardScale } as React.CSSProperties}>
          <div className="board-wrap">
            <EvalBar score={evalScore} orientation={orientation} />
            <div className="board" ref={boardRef}>
              <Chessboard
                options={{
                  ...BOARD_THEME,
                  id: 'review',
                  position: boardFen,
                  boardOrientation: orientation,
                  arrows,
                  squareStyles,
                  allowDragging: retry !== null && !retry.shown,
                  onPieceDrop: click.onPieceDrop,
                  onSquareClick: click.onSquareClick,
                  onPieceDrag: click.onPieceDrag,
                }}
              />
            </div>
          </div>
          <div className="board-controls">
          <div className="nav-buttons">
            <button aria-label={t('game.start')} disabled={!!retry} onClick={() => setPly(0)}>⏮</button>
            <button aria-label={t('game.prevMove')} disabled={!!retry} onClick={() => step(-1)}>◀</button>
            <button aria-label={t('game.nextMove')} disabled={!!retry} onClick={() => step(1)}>▶</button>
            <button aria-label={t('game.end')} disabled={!!retry} onClick={() => setPly(total)}>⏭</button>
          </div>
          {linePick && previewing && (
            <div className="line-preview" role="status">
              <span className="muted">{t('game.previewLine')}</span>{' '}
              <MoveLine
                id={linePick.id}
                from={linePick.from}
                line={{ san: linePick.san }}
                picked={linePick}
                onPick={(p) => setLinePick({ ...p, ply })}
              />{' '}
              <button className="sm" onClick={() => setLinePick(null)}>{t('game.backToGame')}</button>
            </div>
          )}
          </div>
        </div>
        <BoardResizer
          scale={boardScale}
          onChange={setDragScale}
          onCommit={(scale) => {
            setDragScale(null)
            saveUiPrefs({ board_scale: scale })
          }}
        />

        <div className="side-col">
          <div className="side-head">
          {live && <AnalysisPanel state={liveState} />}
          {game.analysis.length > 0 && (
            <WinChart
              points={winPoints}
              ply={retry ? retry.ply - 1 : ply}
              orientation={orientation}
              disabled={!!retry}
              onSelect={setPly}
            />
          )}
          </div>
          <div className="side-body">
          <div className="side-main">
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
              {retrySolved ? (
                <button onClick={() => setRetry({ ...retry, feedback: null, shown: false })}>{t('retry.again')}</button>
              ) : (
                <button onClick={() => setRetry({ ...retry, revealed: true })}>{t('retry.reveal')}</button>
              )}{' '}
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
          {!retry && current?.is_user_move && (
            <MoveNotePanel key={`note-${ply}`} gameId={game.id} ply={ply} note={notes.get(ply)} onSaved={(n) => onNoteSaved(ply, n)} />
          )}
          {!retry && ply > 0 && (
            <ExplainPanel
              gameId={game.id}
              ply={ply}
              userIsWhite={game.color === 'white'}
              onRetry={startRetry}
              picked={previewing ? linePick : null}
              onPickMove={(p) => setLinePick({ ...p, ply })}
            />
          )}

          </div>
          <div className="side-moves">
          <ol className="move-list" ref={moveListRef}>
            {game.moves.map((m) => {
              const a = byPly.get(m.ply)
              const badge = moveBadge(a)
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
                    {notes.has(m.ply) && <span className="note-mark" aria-label={t('notes.hasNote')}>✎</span>}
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
      </div>
    </div>
  )
}
