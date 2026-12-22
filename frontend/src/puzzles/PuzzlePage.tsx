import { useCallback, useEffect, useRef, useState } from 'react'
import { Chessboard } from 'react-chessboard'
import { BOARD_THEME } from '../board/theme'
import { useClickMove } from '../board/useClickMove'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { AttemptResult, Puzzle, PuzzleStoreStatus, ThemeRating } from '../api/types'
import { errorText } from '../lib/errors'
import { uciSquares } from '../lib/game'
import { applyReply, playMove, startProgress } from '../lib/puzzle'

const REPLY_DELAY_MS = 350

function parseThemes(text: string): string[] {
  return text
    .split(/[\s,]+/)
    .map((s) => s.trim())
    .filter(Boolean)
}

type ImportProgress = NonNullable<PuzzleStoreStatus['importing']>

/** Tỷ lệ hoàn thành của bước hiện tại (0..1); null khi chưa biết (bước sắp xếp). */
function fraction(p: ImportProgress): number | null {
  if (p.stage === 'merge') return p.merge_total ? p.merged / p.merge_total : null
  if (p.stage === 'sort') return null
  return p.total_bytes ? p.bytes / p.total_bytes : null
}

function pct(p: ImportProgress): number {
  return Math.floor((fraction(p) ?? 0) * 100)
}

/** Nạp kho puzzle lần đầu (khoảng 300 MB nén), hiện tiến độ theo bước. */
function ImportPanel({ status, onStarted }: { status: PuzzleStoreStatus; onStarted: () => void }) {
  const { t } = useTranslation()
  const importing = status.importing
  const mb = (b: number) => Math.round(b / 1e6)
  return (
    <section className="puzzle-import">
      <p>{t('puzzles.emptyStore')}</p>
      {importing ? (
        <>
          <p className="notice">
            {t(`puzzles.importStage.${importing.stage}`, {
              mb: mb(importing.bytes),
              total: importing.total_bytes ? mb(importing.total_bytes) : '?',
              puzzles: importing.puzzles.toLocaleString(),
              pct: pct(importing),
            })}
          </p>
          <progress max={1} value={fraction(importing) ?? undefined} />
          <p className="muted">{t('puzzles.importResumeNote')}</p>
        </>
      ) : (
        <>
          {status.paused && <p className="notice">{t('puzzles.importPaused')}</p>}
          <button className="primary" onClick={() => api.importPuzzles().then(onStarted, onStarted)}>
            {t(status.paused ? 'puzzles.importResume' : 'puzzles.import')}
          </button>
        </>
      )}
      {status.error && <p className="error">{t('puzzles.importError', { error: status.error })}</p>}
    </section>
  )
}

/** Một bài: trạng thái riêng, tạo lại cho mỗi bài (key = id). Ghi lượt giải đúng một lần. */
function PuzzleBoard({
  puzzle,
  onRecorded,
  nextButton,
}: {
  puzzle: Puzzle
  onRecorded: () => void
  nextButton: React.ReactNode
}) {
  const { t } = useTranslation()
  const [progress, setProgress] = useState(() => startProgress(puzzle))
  const [revealed, setRevealed] = useState(false)
  const [result, setResult] = useState<AttemptResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [started] = useState(() => Date.now())
  const recorded = useRef(false)

  const record = (solved: boolean, wasRevealed: boolean) => {
    if (recorded.current) return
    recorded.current = true
    const seconds = Math.round((Date.now() - started) / 100) / 10
    api.puzzleAttempt(puzzle.id, { solved, revealed: wasRevealed, seconds }).then(
      (r) => {
        setResult(r)
        onRecorded()
      },
      (e: unknown) => setError(errorText(t, e)),
    )
  }

  const onPieceDrop = ({ sourceSquare, targetSquare }: { sourceSquare: string; targetSquare: string | null }) => {
    if (progress.status !== 'playing' || !targetSquare) return false
    const move = playMove(puzzle, progress, sourceSquare, targetSquare)
    if (move.outcome === 'illegal') return false
    setProgress(move.progress)
    if (move.outcome === 'wrong') {
      record(false, false)
      return false
    }
    if (move.outcome === 'solved') record(true, revealed)
    if (move.reply) {
      const reply = move.reply
      window.setTimeout(() => setProgress((p) => applyReply(p, reply)), REPLY_DELAY_MS)
    }
    return true
  }

  const click = useClickMove(progress.fen, progress.status === 'playing', onPieceDrop)

  const reveal = () => {
    setRevealed(true)
    record(false, true)
  }

  const finished = progress.status !== 'playing'
  const showSolution = revealed || finished
  const arrows: { startSquare: string; endSquare: string; color: string }[] = []
  if ((revealed || progress.status === 'failed') && progress.step < puzzle.solution.length) {
    const { from, to } = uciSquares(puzzle.solution[progress.step])
    arrows.push({ startSquare: from, endSquare: to, color: 'rgba(0,128,0,0.9)' })
  }
  const squareStyles: Record<string, React.CSSProperties> = {}
  if (progress.lastMove) {
    const { from, to } = uciSquares(progress.lastMove)
    squareStyles[from] = squareStyles[to] = { background: 'var(--sq-last-move)' }
  }
  Object.assign(squareStyles, click.squareStyles)

  return (
    <div className="review">
      <div className="board-col">
        <div className="board">
          <Chessboard
            options={{
              ...BOARD_THEME,
              id: 'puzzle',
              position: progress.fen,
              boardOrientation: puzzle.to_move,
              arrows,
              squareStyles,
              allowDragging: progress.status === 'playing',
              onPieceDrop: click.onPieceDrop,
              onSquareClick: click.onSquareClick,
              onPieceDrag: click.onPieceDrag,
            }}
          />
        </div>
      </div>
      <div className="side-col">
        <p>
          <strong>{t(`puzzles.toMove.${puzzle.to_move}`)}</strong> · {t('puzzles.rating', { rating: puzzle.rating })}
        </p>
        {!showSolution && <p className="muted">{t('puzzles.find')}</p>}
        {progress.status === 'solved' && <p className="ok">{t('puzzles.solved')}</p>}
        {progress.status === 'failed' && <p className="bad">{t('puzzles.failed')}</p>}
        {showSolution && (
          <p>
            {t('puzzles.solution')} {puzzle.solution_san.join(' ')} ·{' '}
            <span className="muted">{puzzle.themes.join(', ')}</span>
          </p>
        )}
        {error && <p className="error">{error}</p>}
        {result && (
          <ul className="rating-changes">
            {result.ratings.map((r) => (
              <li key={r.group}>
                {t(`puzzles.group.${r.group}`, { defaultValue: r.group })}: {r.before} → {r.after}
              </li>
            ))}
          </ul>
        )}
        <p>
          {!showSolution && <button onClick={reveal}>{t('puzzles.reveal')}</button>}
          {showSolution && nextButton}
        </p>
      </div>
    </div>
  )
}

export function PuzzlePage({ themes: initialThemes }: { themes: string[] }) {
  const { t } = useTranslation()
  const [status, setStatus] = useState<PuzzleStoreStatus | null>(null)
  const [themeText, setThemeText] = useState(initialThemes.join(', '))
  const [queue, setQueue] = useState<Puzzle[]>([])
  const [range, setRange] = useState<[number, number] | null>(null)
  const [ratings, setRatings] = useState<ThemeRating[]>([])
  const [error, setError] = useState<string | null>(null)

  const refreshStatus = useCallback(() => {
    api.puzzleStatus().then(setStatus, (e: unknown) => setError(errorText(t, e)))
  }, [t])
  const refreshRatings = useCallback(() => {
    api.puzzleRatings().then(setRatings, () => {})
  }, [])

  const load = useCallback(
    (themes: string[]) => {
      api.puzzles({ themes }).then(
        (set) => {
          setQueue(set.puzzles)
          setRange(set.rating_range)
          setError(set.puzzles.length === 0 ? t('puzzles.noneFound') : null)
        },
        (e: unknown) => setError(errorText(t, e)),
      )
    },
    [t],
  )

  useEffect(() => {
    refreshStatus()
    refreshRatings()
  }, [refreshStatus, refreshRatings])

  // Đang nạp kho: hỏi lại tiến độ mỗi giây.
  const importing = status?.importing != null
  useEffect(() => {
    if (!importing) return
    const timer = window.setInterval(refreshStatus, 1000)
    return () => window.clearInterval(timer)
  }, [importing, refreshStatus])

  const ready = (status?.count ?? 0) > 0
  useEffect(() => {
    if (ready) load(initialThemes)
  }, [ready, load, initialThemes])

  if (!status) return error ? <p className="error">{error}</p> : <p className="muted">{t('common.loading')}</p>
  if (!ready) return <ImportPanel status={status} onStarted={refreshStatus} />

  const puzzle = queue[0] ?? null
  const nextButton =
    queue.length > 1 ? (
      <button className="primary" onClick={() => setQueue((q) => q.slice(1))}>
        {t('puzzles.next')}
      </button>
    ) : (
      <button className="primary" onClick={() => load(parseThemes(themeText))}>
        {t('puzzles.more')}
      </button>
    )

  return (
    <div className="puzzle-page">
      <div className="toolbar">
        <label>
          {t('puzzles.themes')}{' '}
          <input value={themeText} placeholder="fork, middlegame" onChange={(e) => setThemeText(e.target.value)} />
        </label>
        <button onClick={() => load(parseThemes(themeText))}>{t('puzzles.load')}</button>
        {range && <span className="muted">{t('puzzles.range', { min: range[0], max: range[1] })}</span>}
      </div>
      {error && <p className="error">{error}</p>}

      {puzzle && <PuzzleBoard key={puzzle.id} puzzle={puzzle} onRecorded={refreshRatings} nextButton={nextButton} />}

      <section className="puzzle-ratings">
        <h3>{t('puzzles.ratings')}</h3>
        {ratings.length === 0 ? (
          <p className="muted">{t('puzzles.noRatings')}</p>
        ) : (
          <ul>
            {ratings.map((r) => (
              <li key={r.group}>
                {t(`puzzles.group.${r.group}`, { defaultValue: r.group })}: {r.rating}{' '}
                <span className="muted">
                  (±{r.rd}, {t('puzzles.attempts', { count: r.attempts })})
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
