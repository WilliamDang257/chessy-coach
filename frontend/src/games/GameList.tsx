import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { GameBookmark, GameList as GameListData, GameListItem, SyncStatus } from '../api/types'
import { errorText } from '../lib/errors'
import { analysisStatusText } from '../lib/status'
import { Icon } from '../lib/icons'
import { BookmarkStar } from './BookmarkControl'
import { ImportDialog } from './ImportDialog'

const PAGE = 50
const TIME_CLASSES = ['ultrabullet', 'bullet', 'blitz', 'rapid', 'classical', 'daily'] as const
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

function opponent(g: GameListItem): string {
  const name = g.color === 'white' ? g.black_name : g.white_name
  return `${name ?? '?'}${g.opp_elo ? ` (${g.opp_elo})` : ''}`
}

export function GameList() {
  const { t } = useTranslation()
  const [page, setPage] = useState(0)
  const [data, setData] = useState<GameListData | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [sync, setSync] = useState<SyncStatus | null>(null)
  const [importing, setImporting] = useState(false)
  const [hidden, setHidden] = useState<string[]>(loadHidden)
  const [onlyBookmarked, setOnlyBookmarked] = useState(false)

  const load = useCallback(() => {
    api
      .games({ limit: PAGE, offset: page * PAGE, excludeTimeClasses: hidden, bookmarked: onlyBookmarked || undefined })
      .then(setData, (e: unknown) => setError(errorText(t, e)))
    api.syncStatus().then(setSync, () => {})
  }, [page, hidden, onlyBookmarked, t])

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

  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE)) : 1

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
      <div className="chips time-class-filter" role="group" aria-label={t('games.timeClassFilter')}>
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
      {notice && !syncing && <p className="notice">{notice}</p>}
      {error && <p className="error">{error}</p>}
      {data && data.total === 0 && onlyBookmarked && <p className="empty">{t('bookmark.empty')}</p>}
      {data && data.total === 0 && !onlyBookmarked && data.hidden > 0 && (
        <p className="empty">{t('games.emptyFiltered', { count: data.hidden })}</p>
      )}
      {data && data.total === 0 && !onlyBookmarked && data.hidden === 0 && (
        <div className="empty">
          <p>{t('games.empty')}</p>
          <p>
            <a className="button" href="#/settings">{t('nav.settings')}</a> <button onClick={() => setImporting(true)}>{t('games.import')}</button>
          </p>
        </div>
      )}
      {data && data.total > 0 && (
        <>
          <table>
            <thead>
              <tr>
                <th aria-label={t('bookmark.column')} />
                <th>{t('games.colId')}</th>
                <th>{t('games.colPlayed')}</th>
                <th>{t('games.colOpponent')}</th>
                <th>{t('games.colResult')}</th>
                <th>{t('games.colOpening')}</th>
                <th>{t('games.colMistakes')}</th>
                <th>{t('games.colStatus')}</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((g) => (
                <tr key={g.id} onClick={() => (window.location.hash = `#/games/${g.id}`)} className="clickable">
                  <td className="star-cell">
                    <BookmarkStar gameId={g.id} bookmark={g.bookmark} onChange={(b) => setBookmark(g.id, b)} />
                  </td>
                  <td className="muted">#{g.id}</td>
                  <td>
                    <a className="row-link" href={`#/games/${g.id}`}>{g.played_at.slice(0, 10)}</a>
                    <span className="sub">{g.time_class}</span>
                  </td>
                  <td>
                    <span className={`piece-${g.color}`} /> {opponent(g)}
                  </td>
                  <td className={`result-${g.result}`}>{t(`result.${g.result}`)}</td>
                  <td>
                    {g.opening_name ?? g.eco ?? ''}
                    {g.bookmark?.note && <span className="sub bookmark-note">{g.bookmark.note}</span>}
                  </td>
                  <td>
                    {(['blunder', 'mistake', 'missed_tactic'] as const).map((k) =>
                      g.mistake_counts[k] ? (
                        <span key={k} className={`chip badge-${k}`} title={t(`class.${k}`)}>
                          {g.mistake_counts[k]}
                        </span>
                      ) : null,
                    )}
                  </td>
                  <td>
                    {g.analysis_status === 'done' ? (
                      <span className="muted">{analysisStatusText(t, g)}</span>
                    ) : g.analysis_status === 'pending' && g.analysis_prioritized ? (
                      <span className="pill status-prioritized" title={t('games.prioritizedHint')}>
                        {t('games.prioritized')}
                      </span>
                    ) : (
                      <span className={`pill status-${g.analysis_status}`}>{analysisStatusText(t, g)}</span>
                    )}
                    {(g.analysis_status === 'none' || (g.analysis_status === 'pending' && !g.analysis_prioritized)) && (
                      <button
                        className="sm prioritize"
                        disabled={prioritizing === g.id}
                        title={t('games.prioritizeHint')}
                        onClick={(e) => {
                          e.stopPropagation()
                          void prioritize(g.id)
                        }}
                      >
                        {t(g.analysis_status === 'none' ? 'games.analyzeNow' : 'games.prioritize')}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {pages > 1 && (
            <div className="pager">
              <button className="sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>{t('games.prev')}</button>
              <span className="muted small">{t('games.page', { page: page + 1, pages })}</span>
              <button className="sm" disabled={page + 1 >= pages} onClick={() => setPage((p) => p + 1)}>{t('games.next')}</button>
            </div>
          )}
        </>
      )}
      {importing && <ImportDialog onClose={() => setImporting(false)} onImported={load} />}
    </div>
  )
}
