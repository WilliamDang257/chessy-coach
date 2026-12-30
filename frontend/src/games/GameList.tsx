import { useCallback, useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { GameBookmark, GameList as GameListData, GameListItem, SyncStatus } from '../api/types'
import { errorText } from '../lib/errors'
import { analysisStatusText } from '../lib/status'
import { Icon } from '../lib/icons'
import { Stat } from '../lib/Stat'
import { BookmarkStar } from './BookmarkControl'
import { ImportDialog } from './ImportDialog'

const PAGE = 50
const SEARCH_DELAY_MS = 300
const TIME_CLASSES = ['ultrabullet', 'bullet', 'blitz', 'rapid', 'classical', 'daily'] as const
const RESULTS = ['all', 'win', 'draw', 'loss'] as const
const COLORS = ['all', 'white', 'black'] as const
const MISTAKES = ['blunder', 'mistake', 'missed_tactic'] as const
const HIDDEN_KEY = 'games.hiddenTimeClasses'
const DEFAULT_HIDDEN = ['ultrabullet', 'bullet']

/** Thể thức đang ẩn, lưu trong localStorage; mặc định ẩn bullet và ultrabullet. */
function loadHidden(): string[] {
  try {
    const raw = window.localStorage.getItem(HIDDEN_KEY)
    const parsed: unknown = raw ? JSON.parse(raw) : null
    if (Array.isArray(parsed)) return parsed.filter((x): x is string => typeof x === 'string')
  } catch {
    // localStorage hỏng hoặc không dùng được: về mặc định
  }
  return DEFAULT_HIDDEN
}

/** Gộp các ván liền nhau cùng ngày (danh sách đã xếp mới nhất trước). */
function byDay(items: GameListItem[]): [string, GameListItem[]][] {
  const days = new Map<string, GameListItem[]>()
  for (const g of items) {
    const day = g.played_at.slice(0, 10)
    days.set(day, [...(days.get(day) ?? []), g])
  }
  return [...days]
}

function dayLabel(day: string, lang: string): string {
  return new Date(`${day}T00:00:00`).toLocaleDateString(lang, { weekday: 'short', day: 'numeric', month: 'long', year: 'numeric' })
}

function GameRow({
  game: g,
  prioritizing,
  onPrioritize,
  onBookmark,
}: {
  game: GameListItem
  prioritizing: boolean
  onPrioritize: () => void
  onBookmark: (b: GameBookmark | null) => void
}) {
  const { t } = useTranslation()
  const opponent = g.color === 'white' ? g.black_name : g.white_name
  const queued = g.analysis_status === 'pending' && g.analysis_prioritized
  const canPrioritize = g.analysis_status === 'none' || (g.analysis_status === 'pending' && !g.analysis_prioritized)
  return (
    <li className={`game-row game-${g.result}`}>
      <BookmarkStar gameId={g.id} bookmark={g.bookmark} onChange={onBookmark} />
      <span className={`game-result result-${g.result}`}>{t(`result.${g.result}`)}</span>
      <div className="game-main">
        <a className="game-link" href={`#/games/${g.id}`}>
          <span className={`piece-${g.color}`} title={t(`games.color.${g.color}`)} /> {t('games.vs')} {opponent ?? '?'}
        </a>
        {g.opp_elo && <span className="muted small"> {g.opp_elo}</span>}
        <p className="muted small">
          {g.opening_name ?? g.eco ?? t('games.noOpening')}
        </p>
        {g.bookmark?.note && <p className="small bookmark-note">{g.bookmark.note}</p>}
      </div>
      <span className="game-meta">
        <span className="pill">{g.time_class}</span>
        <span className="muted small">#{g.id}</span>
      </span>
      <span className="game-mistakes">
        {MISTAKES.map((k) =>
          g.mistake_counts[k] ? (
            <span key={k} className={`chip badge-${k}`} title={t(`class.${k}`)}>
              {g.mistake_counts[k]}
            </span>
          ) : null,
        )}
        {g.analysis_status === 'done' && MISTAKES.every((k) => !g.mistake_counts[k]) && (
          <span className="muted small">{t('games.clean')}</span>
        )}
      </span>
      <span className="game-status">
        {g.analysis_status === 'done' ? (
          <span className="muted small">{analysisStatusText(t, g)}</span>
        ) : (
          <span className={`pill status-${queued ? 'prioritized' : g.analysis_status}`} title={queued ? t('games.prioritizedHint') : undefined}>
            {queued ? t('games.prioritized') : analysisStatusText(t, g)}
          </span>
        )}
        {canPrioritize && (
          <button className="sm" disabled={prioritizing} title={t('games.prioritizeHint')} onClick={onPrioritize}>
            {t(g.analysis_status === 'none' ? 'games.analyzeNow' : 'games.prioritize')}
          </button>
        )}
      </span>
    </li>
  )
}

export function GameList() {
  const { t, i18n } = useTranslation()
  const [page, setPage] = useState(0)
  const [data, setData] = useState<GameListData | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [sync, setSync] = useState<SyncStatus | null>(null)
  const [importing, setImporting] = useState(false)
  const [hidden, setHidden] = useState<string[]>(loadHidden)
  const [onlyBookmarked, setOnlyBookmarked] = useState(false)
  const [result, setResult] = useState<(typeof RESULTS)[number]>('all')
  const [color, setColor] = useState<(typeof COLORS)[number]>('all')
  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')

  // Chờ người dùng ngừng gõ rồi mới tìm.
  useEffect(() => {
    if (search.trim() === query) return
    const timer = window.setTimeout(() => {
      setQuery(search.trim())
      setPage(0)
    }, SEARCH_DELAY_MS)
    return () => window.clearTimeout(timer)
  }, [search, query])

  const load = useCallback(() => {
    api
      .games({
        limit: PAGE,
        offset: page * PAGE,
        excludeTimeClasses: hidden,
        bookmarked: onlyBookmarked || undefined,
        result: result === 'all' ? undefined : result,
        color: color === 'all' ? undefined : color,
        q: query || undefined,
      })
      .then(setData, (e: unknown) => setError(errorText(t, e)))
    api.syncStatus().then(setSync, () => {})
  }, [page, hidden, onlyBookmarked, result, color, query, t])

  const setBookmark = (id: number, b: GameBookmark | null) => {
    // Đang lọc “chỉ ván đã đánh dấu”: bỏ dấu thì tải lại để ván rời khỏi danh sách.
    if (onlyBookmarked && !b) return load()
    setData((d) => d && { ...d, items: d.items.map((g) => (g.id === id ? { ...g, bookmark: b } : g)) })
  }

  // Đưa ván lên đầu hàng đợi (ưu tiên của người dùng, như khi mở ván); ván đang chạy không bị ngắt.
  const [prioritizing, setPrioritizing] = useState<number | null>(null)
  const prioritize = async (id: number) => {
    setPrioritizing(id)
    try {
      await api.reanalyze(id)
      load()
    } catch (e: unknown) {
      setError(errorText(t, e))
    } finally {
      setPrioritizing(null)
    }
  }

  const toggleTimeClass = (tc: string) => {
    const next = hidden.includes(tc) ? hidden.filter((x) => x !== tc) : [...hidden, tc]
    setHidden(next)
    setPage(0)
    try {
      window.localStorage.setItem(HIDDEN_KEY, JSON.stringify(next))
    } catch {
      // không lưu được thì chỉ áp dụng trong phiên này
    }
  }

  // Đang đồng bộ hoặc có ván đang phân tích trên trang: làm mới dày hơn để thấy tiến độ; bình thường 10 s.
  const syncing = (sync?.progress.length ?? 0) > 0
  const analysing = data?.items.some((g) => g.analysis_status === 'running') ?? false
  const busy = syncing || analysing
  useEffect(() => {
    load()
    const timer = window.setInterval(load, busy ? 3000 : 10000)
    return () => window.clearInterval(timer)
  }, [load, busy])

  const syncNow = async () => {
    try {
      const r = await api.syncNow()
      setNotice(t('games.syncQueued', { platforms: [...r.queued, ...r.already_running].join(', ') }))
      load()
    } catch (e) {
      setNotice(errorText(t, e))
    }
  }

  const days = useMemo(() => byDay(data?.items ?? []), [data])
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE)) : 1
  const filtered = result !== 'all' || color !== 'all' || query !== ''
  const res = data?.results
  const clearFilters = () => {
    setResult('all')
    setColor('all')
    setSearch('')
    setQuery('')
    setPage(0)
  }

  return (
    <div className="game-list">
      <div className="toolbar">
        <h2>{t('games.title')}</h2>
        {!!sync?.games_pending_analysis && (
          <span className="pill status-pending">{t('games.pendingAnalysis', { count: sync.games_pending_analysis })}</span>
        )}
        <button onClick={() => setImporting(true)}>{t('games.import')}</button>
        <button className="primary" onClick={() => void syncNow()}>{t('games.syncNow')}</button>
      </div>
      {sync?.progress.map((p) => (
        <p key={p.platform} className="notice" role="status">
          {p.total !== null
            ? t('games.syncProgressMonths', { platform: p.platform, done: p.done, total: p.total, added: p.added })
            : t('games.syncProgressGames', { platform: p.platform, done: p.done, added: p.added })}
        </p>
      ))}
      {notice && !syncing && <p className="notice">{notice}</p>}
      {error && <p className="error">{error}</p>}

      {data && res && data.total > 0 && (
        <div className="stats">
          <Stat value={data.total.toLocaleString(i18n.language)} label={t('games.stats.total')} />
          <Stat value={`${Math.round(((res.win + res.draw / 2) / data.total) * 100)}%`} label={t('games.stats.score')} />
          <div className="stat stat-wide">
            <span className="wdl-bar" role="img" aria-label={t('games.stats.wdl', res)}>
              {(['win', 'draw', 'loss'] as const).map((k) => (
                <i key={k} className={`wdl-${k}`} style={{ flexGrow: res[k] }} />
              ))}
            </span>
            <span>{t('games.stats.wdl', res)}</span>
          </div>
        </div>
      )}

      <div className="filter-bar">
        <input
          type="search"
          value={search}
          placeholder={t('games.search')}
          aria-label={t('games.search')}
          onChange={(e) => setSearch(e.target.value)}
        />
        <div className="segmented" role="group" aria-label={t('games.colResult')}>
          {RESULTS.map((r) => (
            <button key={r} aria-pressed={result === r} onClick={() => { setResult(r); setPage(0) }}>
              {t(r === 'all' ? 'games.anyResult' : `result.${r}`)}
            </button>
          ))}
        </div>
        <div className="segmented" role="group" aria-label={t('games.colorFilter')}>
          {COLORS.map((c) => (
            <button key={c} aria-pressed={color === c} onClick={() => { setColor(c); setPage(0) }}>
              {t(`games.color.${c}`)}
            </button>
          ))}
        </div>
        <button
          type="button"
          className={`chip-btn${onlyBookmarked ? ' active' : ''}`}
          aria-pressed={onlyBookmarked}
          onClick={() => {
            setOnlyBookmarked((v) => !v)
            setPage(0)
          }}
        >
          <Icon name="star" size={12} /> {t('bookmark.onlyMarked')}
        </button>
        <div className="chips" role="group" aria-label={t('games.timeClassFilter')}>
          <span className="muted small">{t('games.timeClassFilter')}</span>
          {TIME_CLASSES.map((tc) => (
            <button
              key={tc}
              type="button"
              className={`chip-btn${hidden.includes(tc) ? '' : ' active'}`}
              aria-pressed={!hidden.includes(tc)}
              onClick={() => toggleTimeClass(tc)}
            >
              {tc}
            </button>
          ))}
          {!!data?.hidden && data.total > 0 && (
            <span className="muted small">{t('games.hiddenCount', { count: data.hidden })}</span>
          )}
        </div>
      </div>

      {data && data.total === 0 && (
        <div className="empty">
          {filtered ? (
            <>
              <p>{t('games.emptySearch')}</p>
              <button onClick={clearFilters}>{t('games.clearFilters')}</button>
            </>
          ) : onlyBookmarked ? (
            <p>{t('bookmark.empty')}</p>
          ) : data.hidden > 0 ? (
            <p>{t('games.emptyFiltered', { count: data.hidden })}</p>
          ) : (
            <>
              <p>{t('games.empty')}</p>
              <a className="button" href="#/settings">{t('nav.settings')}</a>
              <button onClick={() => setImporting(true)}>{t('games.import')}</button>
            </>
          )}
        </div>
      )}
      {days.map(([day, items]) => (
        <section key={day} className="game-day">
          <h3>
            {dayLabel(day, i18n.language)} <span className="muted small">{t('games.dayCount', { count: items.length })}</span>
          </h3>
          <ul>
            {items.map((g) => (
              <GameRow
                key={g.id}
                game={g}
                prioritizing={prioritizing === g.id}
                onPrioritize={() => void prioritize(g.id)}
                onBookmark={(b) => setBookmark(g.id, b)}
              />
            ))}
          </ul>
        </section>
      ))}
      {data && data.total > 0 && pages > 1 && (
        <div className="pager">
          <button className="sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>{t('games.prev')}</button>
          <span className="muted small">{t('games.page', { page: page + 1, pages })}</span>
          <button className="sm" disabled={page + 1 >= pages} onClick={() => setPage((p) => p + 1)}>{t('games.next')}</button>
        </div>
      )}
      {importing && <ImportDialog onClose={() => setImporting(false)} onImported={load} />}
    </div>
  )
}
