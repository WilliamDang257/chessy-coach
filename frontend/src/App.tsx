import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError, api } from './api/client'
import type { Health } from './api/types'
import { BenchmarksPage } from './benchmarks/BenchmarksPage'
import { GameList } from './games/GameList'
import { GameView } from './games/GameView'
import { GoalsPage } from './goals/GoalsPage'
import { ImprovePage } from './goals/ImprovePage'
import { ProfilePage } from './profile/ProfilePage'
import { PuzzlePage } from './puzzles/PuzzlePage'
import { ReviewPage } from './review/ReviewPage'
import { CoordinatesPage } from './study/CoordinatesPage'
import { LessonPage, StudyReviewPage } from './study/LessonPage'
import { QuizPage } from './study/QuizPage'
import { StudyPage } from './study/StudyPage'
import { SettingsPage } from './settings/SettingsPage'
import { UpdateBanner } from './settings/Updates'
import { TipsPage } from './tips/TipsPage'
import { Icon } from './lib/icons'
import { applyTheme } from './lib/theme'
import { applyUiPrefs, saveUiPrefs, useUiPrefs } from './lib/uiPrefs'

export type Route =
  | { page: 'games' }
  | { page: 'game'; id: number; ply?: number }
  | { page: 'settings' }
  | { page: 'tips' }
  | { page: 'goals' }
  | { page: 'puzzles'; themes: string[] }
  | { page: 'review' }
  | { page: 'improve' }
  | { page: 'profile' }
  | { page: 'benchmarks' }
  | { page: 'study'; lesson?: string }

export function parseRoute(hash: string): Route {
  const game = /^#\/games\/(\d+)(?:\?ply=(\d+))?$/.exec(hash)
  if (game) return game[2] ? { page: 'game', id: Number(game[1]), ply: Number(game[2]) } : { page: 'game', id: Number(game[1]) }
  if (hash === '#/improve') return { page: 'improve' }
  if (hash === '#/profile') return { page: 'profile' }
  if (hash === '#/settings') return { page: 'settings' }
  if (hash === '#/tips') return { page: 'tips' }
  if (hash === '#/goals') return { page: 'goals' }
  if (hash === '#/review') return { page: 'review' }
  if (hash === '#/benchmarks') return { page: 'benchmarks' }
  const study = /^#\/study(?:\/([a-z0-9-]+))?$/.exec(hash)
  if (study) return study[1] ? { page: 'study', lesson: study[1] } : { page: 'study' }
  const puzzles = /^#\/puzzles(?:\?themes=([\w,]*))?$/.exec(hash)
  if (puzzles) return { page: 'puzzles', themes: (puzzles[1] ?? '').split(',').filter(Boolean) }
  return { page: 'games' }
}

/** Trang con của Study không phải bài học. */
const STUDY_PAGES = ['review', 'quiz', 'coordinates']

const NAV = [
  { page: 'games', icon: 'games' },
  { page: 'profile', icon: 'profile' },
  { page: 'goals', icon: 'goals' },
  { page: 'benchmarks', icon: 'benchmarks' },
  { page: 'improve', icon: 'improve' },
  { page: 'study', icon: 'study' },
  { page: 'puzzles', icon: 'puzzles' },
  { page: 'review', icon: 'review' },
  { page: 'tips', icon: 'tips' },
  { page: 'settings', icon: 'settings' },
] as const

function activePage(route: Route): string {
  return route.page === 'game' ? 'games' : route.page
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
  const collapsed = useUiPrefs().sidebar_collapsed
  const toggleLabel = t(collapsed ? 'nav.expand' : 'nav.collapse')
  const [health, setHealth] = useState<Health | null>(null)
  const [unauthorized, setUnauthorized] = useState(false)

  useEffect(() => {
    api.health().then(setHealth, () => {})
    api.settings().then(
      (s) => {
        void i18n.changeLanguage(s.language)
        applyTheme(s.theme)
        applyUiPrefs(s.ui_prefs)
      },
      (e: unknown) => {
        if (e instanceof ApiError && e.status === 401) setUnauthorized(true)
      },
    )
  }, [i18n])

  return (
    <div className={collapsed ? 'app collapsed' : 'app'}>
      <aside className="sidebar">
        <a href="#/games" className="brand">
          <span className="brand-mark" aria-hidden="true">♞</span>
          <span className="brand-name">{t('app.title')}</span>
        </a>
        <nav>
          {NAV.map(({ page, icon }) => (
            <a key={page} href={`#/${page}`} className={activePage(route) === page ? 'active' : ''} title={t(`nav.${page}`)}>
              <Icon name={icon} />
              <span className="label">{t(`nav.${page}`)}</span>
            </a>
          ))}
        </nav>
        <button
          className="ghost sidebar-toggle"
          aria-expanded={!collapsed}
          aria-label={toggleLabel}
          title={toggleLabel}
          onClick={() => saveUiPrefs({ sidebar_collapsed: !collapsed })}
        >
          <Icon name={collapsed ? 'expand' : 'collapse'} />
          <span className="label">{toggleLabel}</span>
        </button>
      </aside>
      <div className="content">
        {unauthorized && <p className="error banner">{t('app.unauthorized')}</p>}
        {!unauthorized && <UpdateBanner />}
        {health && !health.engine.available && (
          <p className="error banner">{t('app.engineMissing', { error: health.engine.error ?? '' })}</p>
        )}
        <main className={route.page === 'game' ? 'fill' : ''}>
        {route.page === 'games' && <GameList />}
        {route.page === 'game' && <GameView key={`${route.id}-${route.ply ?? ''}`} id={route.id} initialPly={route.ply} />}
        {route.page === 'settings' && <SettingsPage />}
        {route.page === 'tips' && <TipsPage />}
        {route.page === 'goals' && <GoalsPage />}
        {route.page === 'review' && <ReviewPage />}
        {route.page === 'improve' && <ImprovePage />}
        {route.page === 'profile' && <ProfilePage />}
        {route.page === 'benchmarks' && <BenchmarksPage />}
        {route.page === 'study' && !route.lesson && <StudyPage />}
        {route.page === 'study' && route.lesson === 'review' && <StudyReviewPage />}
        {route.page === 'study' && route.lesson === 'quiz' && <QuizPage />}
        {route.page === 'study' && route.lesson === 'coordinates' && <CoordinatesPage />}
        {route.page === 'study' && route.lesson && !STUDY_PAGES.includes(route.lesson) && <LessonPage key={route.lesson} id={route.lesson} />}
        {route.page === 'puzzles' && <PuzzlePage key={route.themes.join(',')} themes={route.themes} />}
        </main>
      </div>
    </div>
  )
}
