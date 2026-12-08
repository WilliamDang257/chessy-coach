import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { GameList as GameListData, GameListItem } from '../api/types'
import { errorText } from '../lib/errors'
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
  const [pending, setPending] = useState(0)
  const [importing, setImporting] = useState(false)

  const load = useCallback(() => {
    api.games({ limit: PAGE, offset: page * PAGE }).then(setData, (e: unknown) => setError(errorText(t, e)))
    api.syncStatus().then((s) => setPending(s.games_pending_analysis), () => {})
  }, [page, t])

  useEffect(() => {
    load()
    const timer = window.setInterval(load, 10000) // ván mới từ đồng bộ nền / phân tích xong
    return () => window.clearInterval(timer)
  }, [load])

  const syncNow = async () => {
    try {
      const r = await api.syncNow()
      setNotice(t('games.syncQueued', { platforms: [...r.queued, ...r.already_running].join(', ') }))
    } catch (e) {
      setNotice(errorText(t, e))
    }
  }

  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE)) : 1

  return (
    <div className="game-list">
      <div className="toolbar">
        <h2>{t('games.title')}</h2>
        <button onClick={() => setImporting(true)}>{t('games.import')}</button>
        <button onClick={() => void syncNow()}>{t('games.syncNow')}</button>
        {pending > 0 && <span className="muted">{t('games.pendingAnalysis', { count: pending })}</span>}
      </div>
      {notice && <p className="notice">{notice}</p>}
      {error && <p className="error">{error}</p>}
      {data && data.total === 0 && <p className="muted">{t('games.empty')}</p>}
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
                    <a href={`#/games/${g.id}`}>{g.played_at.slice(0, 10)}</a> <span className="muted">{g.time_class}</span>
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
                  <td>{t(`status.${g.analysis_status}`)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="pager">
            <button disabled={page === 0} onClick={() => setPage((p) => p - 1)}>{t('games.prev')}</button>
            <span>{t('games.page', { page: page + 1, pages })}</span>
            <button disabled={page + 1 >= pages} onClick={() => setPage((p) => p + 1)}>{t('games.next')}</button>
          </div>
        </>
      )}
      {importing && <ImportDialog onClose={() => setImporting(false)} onImported={load} />}
    </div>
  )
}
