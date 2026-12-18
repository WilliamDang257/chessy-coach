import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError, api } from './api/client'
import type { Health } from './api/types'
import { GameList } from './games/GameList'
import { GameView } from './games/GameView'
import { GoalsPage } from './goals/GoalsPage'
import { ImprovePage } from './goals/ImprovePage'
import { PuzzlePage } from './puzzles/PuzzlePage'
import { ReviewPage } from './review/ReviewPage'
import { SettingsPage } from './settings/SettingsPage'
import { TipsPage } from './tips/TipsPage'

export type Route =
  | { page: 'games' }
  | { page: 'game'; id: number; ply?: number }
  | { page: 'settings' }
  | { page: 'tips' }
  | { page: 'goals' }
  | { page: 'puzzles'; themes: string[] }
  | { page: 'review' }
  | { page: 'improve' }

export function parseRoute(hash: string): Route {
  const game = /^#\/games\/(\d+)(?:\?ply=(\d+))?$/.exec(hash)
  if (game) return game[2] ? { page: 'game', id: Number(game[1]), ply: Number(game[2]) } : { page: 'game', id: Number(game[1]) }
  if (hash === '#/improve') return { page: 'improve' }
  if (hash === '#/settings') return { page: 'settings' }
  if (hash === '#/tips') return { page: 'tips' }
  if (hash === '#/goals') return { page: 'goals' }
  if (hash === '#/review') return { page: 'review' }
  const puzzles = /^#\/puzzles(?:\?themes=([\w,]*))?$/.exec(hash)
  if (puzzles) return { page: 'puzzles', themes: (puzzles[1] ?? '').split(',').filter(Boolean) }
  return { page: 'games' }
}

function useHashRoute(): Route {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash))
  useEffect(() => {
    const onChange = () => setRoute(parseRoute(window.location.hash))
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return route
}

export default function App() {
  const { t, i18n } = useTranslation()
  const route = useHashRoute()
  const [health, setHealth] = useState<Health | null>(null)
  const [unauthorized, setUnauthorized] = useState(false)

  useEffect(() => {
    api.health().then(setHealth, () => {})
    api.settings().then(
      (s) => void i18n.changeLanguage(s.language),
      (e: unknown) => {
        if (e instanceof ApiError && e.status === 401) setUnauthorized(true)
      },
    )
  }, [i18n])

  return (
    <div className="app">
      <header>
        <span className="brand">{t('app.title')}</span>
        <nav>
          <a href="#/games" className={route.page === 'games' || route.page === 'game' ? 'active' : ''}>
            {t('nav.games')}
          </a>
          <a href="#/goals" className={route.page === 'goals' ? 'active' : ''}>{t('nav.goals')}</a>
          <a href="#/improve" className={route.page === 'improve' ? 'active' : ''}>{t('nav.improve')}</a>
          <a href="#/puzzles" className={route.page === 'puzzles' ? 'active' : ''}>{t('nav.puzzles')}</a>
          <a href="#/review" className={route.page === 'review' ? 'active' : ''}>{t('nav.review')}</a>
          <a href="#/tips" className={route.page === 'tips' ? 'active' : ''}>{t('nav.tips')}</a>
          <a href="#/settings" className={route.page === 'settings' ? 'active' : ''}>{t('nav.settings')}</a>
        </nav>
      </header>
      {unauthorized && <p className="error banner">{t('app.unauthorized')}</p>}
      {health && !health.engine.available && (
        <p className="error banner">{t('app.engineMissing', { error: health.engine.error ?? '' })}</p>
      )}
      <main>
        {route.page === 'games' && <GameList />}
        {route.page === 'game' && <GameView key={`${route.id}-${route.ply ?? ''}`} id={route.id} initialPly={route.ply} />}
        {route.page === 'settings' && <SettingsPage />}
        {route.page === 'tips' && <TipsPage />}
        {route.page === 'goals' && <GoalsPage />}
        {route.page === 'review' && <ReviewPage />}
        {route.page === 'improve' && <ImprovePage />}
        {route.page === 'puzzles' && <PuzzlePage key={route.themes.join(',')} themes={route.themes} />}
      </main>
    </div>
  )
}
