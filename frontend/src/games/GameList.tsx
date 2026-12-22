import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { GameList as GameListData, GameListItem, SyncStatus } from '../api/types'
import { errorText } from '../lib/errors'
import { analysisStatusText } from '../lib/status'
import { ImportDialog } from './ImportDialog'

const PAGE = 50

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

  const load = useCallback(() => {
    api.games({ limit: PAGE, offset: page * PAGE }).then(setData, (e: unknown) => setError(errorText(t, e)))
    api.syncStatus().then(setSync, () => {})
  }, [page, t])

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
      {notice && !syncing && <p className="notice">{notice}</p>}
      {error && <p className="error">{error}</p>}
      {data && data.total === 0 && (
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
                  <td>
                    <a className="row-link" href={`#/games/${g.id}`}>{g.played_at.slice(0, 10)}</a>
                    <span className="sub">{g.time_class}</span>
                  </td>
                  <td>
                    <span className={`piece-${g.color}`} /> {opponent(g)}
                  </td>
                  <td className={`result-${g.result}`}>{t(`result.${g.result}`)}</td>
                  <td>{g.opening_name ?? g.eco ?? ''}</td>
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
                    ) : (
                      <span className={`pill status-${g.analysis_status}`}>{analysisStatusText(t, g)}</span>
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
