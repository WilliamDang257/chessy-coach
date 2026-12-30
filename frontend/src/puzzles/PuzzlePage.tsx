import { useCallback, useEffect, useRef, useState } from 'react'
import { Chessboard } from 'react-chessboard'
import { BOARD_THEME } from '../board/theme'
import { useClickMove } from '../board/useClickMove'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { AttemptResult, Puzzle, PuzzleStoreStatus, ThemeRating } from '../api/types'
import { errorText } from '../lib/errors'
import { uciSquares } from '../lib/game'
import { Stat } from '../lib/Stat'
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
  children,
}: {
  puzzle: Puzzle
  onRecorded: (solved: boolean) => void
  nextButton: React.ReactNode
  children?: React.ReactNode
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
        onRecorded(solved)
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
        <section className="card puzzle-card">
          <p className="study-card-tags">
            <span className="pill"><span className={`piece-${puzzle.to_move}`} />{t(`puzzles.toMove.${puzzle.to_move}`)}</span>
            <span className="pill">{t('puzzles.rating', { rating: puzzle.rating })}</span>
          </p>
          {!showSolution && <p className="study-prompt">{t('puzzles.find')}</p>}
          {progress.status === 'solved' && <p className="study-prompt ok" role="status">{t('puzzles.solved')}</p>}
          {progress.status === 'failed' && <p className="study-prompt bad" role="status">{t('puzzles.failed')}</p>}
          {showSolution && (
            <>
              <p>{t('puzzles.solution')} <strong>{puzzle.solution_san.join(' ')}</strong></p>
              <p className="study-card-tags">{puzzle.themes.map((x) => <span key={x} className="pill">{x}</span>)}</p>
            </>
          )}
          {error && <p className="error">{error}</p>}
          {result && (
            <ul className="rating-changes">
              {result.ratings.map((r) => (
                <li key={r.group} className={r.after >= r.before ? 'up' : 'down'}>
                  {t(`puzzles.group.${r.group}`, { defaultValue: r.group })}: {r.before} → {r.after}
                </li>
              ))}
            </ul>
          )}
          <div className="study-actions">
            {!showSolution && <button onClick={reveal}>{t('puzzles.reveal')}</button>}
            {showSolution && nextButton}
          </div>
        </section>
        {children}
      </div>
    </div>
  )
}

/** Nhóm Elo và một chủ đề Lichess đại diện để luyện riêng nhóm đó. */
const GROUP_THEME: Record<string, string> = {
  mate: 'mate', fork: 'fork', pin: 'pin', skewer: 'skewer', discovered: 'discoveredAttack', hanging: 'hangingPiece',
  trapped: 'trappedPiece', removal: 'deflection', intermezzo: 'intermezzo', sacrifice: 'sacrifice', defense: 'defensiveMove',
  quiet: 'quietMove', attack: 'kingsideAttack', promotion: 'advancedPawn', endgame_pawn: 'pawnEndgame',
  endgame_rook: 'rookEndgame', endgame_minor: 'bishopEndgame', endgame_queen: 'queenEndgame',
}
const PHASES = ['opening', 'middlegame', 'endgame']

/** Chọn nhanh chủ đề: bấm một nhóm để luyện, giai đoạn để thu hẹp; ô nhập cho chủ đề Lichess bất kỳ. */
function ThemePicker({
  themes,
  ratings,
  onPick,
}: {
  themes: string[]
  ratings: ThemeRating[]
  onPick: (themes: string[]) => void
}) {
  const { t } = useTranslation()
  const [text, setText] = useState(themes.join(', '))
  const [shown, setShown] = useState(themes)
  if (shown !== themes) {
    // Bộ lọc đổi từ ngoài (link hoặc nút nhóm): cập nhật ô nhập theo.
    setShown(themes)
    setText(themes.join(', '))
  }
  const rated = new Map(ratings.map((r) => [r.group, r]))
  const phase = themes.find((x) => PHASES.includes(x))
  const motifs = themes.filter((x) => !PHASES.includes(x))
  return (
    <section className="card puzzle-themes">
      <div className="section-head">
        <h3>{t('puzzles.pickTitle')}</h3>
        <div className="segmented" role="group" aria-label={t('puzzles.phase')}>
          {[undefined, ...PHASES].map((p) => (
            <button key={p ?? 'all'} aria-pressed={phase === p} onClick={() => onPick(p ? [...motifs, p] : motifs)}>
              {t(p ? `phase.${p}` : 'puzzles.anyPhase')}
            </button>
          ))}
        </div>
      </div>
      <ul className="theme-grid">
        <li>
          <button aria-pressed={motifs.length === 0} onClick={() => onPick(phase ? [phase] : [])}>
            <strong>{t('puzzles.mixed')}</strong>
            <span>{rated.has('overall') ? `Elo ${rated.get('overall')!.rating}` : t('puzzles.unrated')}</span>
          </button>
        </li>
        {Object.entries(GROUP_THEME).map(([group, theme]) => {
          const r = rated.get(group)
          return (
            <li key={group}>
              <button aria-pressed={motifs.includes(theme)} onClick={() => onPick(phase ? [theme, phase] : [theme])}>
                <strong>{t(`puzzles.group.${group}`)}</strong>
                <span title={r ? `±${r.rd}` : undefined}>
                  {r ? `Elo ${r.rating} · ${t('puzzles.attempts', { count: r.attempts })}` : t('puzzles.unrated')}
                </span>
              </button>
            </li>
          )
        })}
      </ul>
      <form
        className="theme-form"
        onSubmit={(e) => {
          e.preventDefault()
          onPick(parseThemes(text))
        }}
      >
        <label>
          {t('puzzles.themes')}
          <input value={text} placeholder="fork, middlegame" onChange={(e) => setText(e.target.value)} />
        </label>
        <button type="submit">{t('puzzles.load')}</button>
      </form>
    </section>
  )
}

export function PuzzlePage({ themes: initialThemes }: { themes: string[] }) {
  const { t } = useTranslation()
  const [status, setStatus] = useState<PuzzleStoreStatus | null>(null)
  const [themes, setThemes] = useState(initialThemes)
  const [session, setSession] = useState<boolean[]>([])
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
  const pick = (next: string[]) => {
    setThemes(next)
    load(next)
  }

  if (!status) return error ? <p className="error">{error}</p> : <p className="muted">{t('common.loading')}</p>
  if (!ready) return <ImportPanel status={status} onStarted={refreshStatus} />

  const puzzle = queue[0] ?? null
  const nextButton =
    queue.length > 1 ? (
      <button className="primary" onClick={() => setQueue((q) => q.slice(1))}>
        {t('puzzles.next')}
      </button>
    ) : (
      <button className="primary" onClick={() => load(themes)}>
        {t('puzzles.more')}
      </button>
    )

  const solved = session.filter(Boolean).length
  const overall = ratings.find((r) => r.group === 'overall')
  return (
    <div className="puzzle-page">
      <header className="page-head">
        <h2>{t('nav.puzzles')}</h2>
        <p className="muted">
          {t('puzzles.intro')} {range && <span>{t('puzzles.range', { min: range[0], max: range[1] })}</span>}
        </p>
      </header>
      {error && <p className="error">{error}</p>}
      {puzzle && (
        <PuzzleBoard
          key={puzzle.id}
          puzzle={puzzle}
          nextButton={nextButton}
          onRecorded={(ok) => {
            setSession((s) => [...s, ok])
            refreshRatings()
          }}
        >
          <section className="card">
            <h3>{t('puzzles.session')}</h3>
            <div className="stats">
              <Stat value={overall?.rating ?? '–'} label={t('puzzles.overall')} />
              <Stat value={`${solved}/${session.length}`} label={t('puzzles.sessionSolved')} />
            </div>
            {session.length > 0 && (
              <div className="study-dots" aria-hidden="true">
                {session.slice(-20).map((ok, i) => <span key={i} className={ok ? 'right' : 'wrong'} />)}
              </div>
            )}
          </section>
        </PuzzleBoard>
      )}
      <ThemePicker themes={themes} ratings={ratings} onPick={pick} />
    </div>
  )
}
