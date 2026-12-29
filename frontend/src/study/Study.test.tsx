import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { parseRoute } from '../App'
import { api } from '../api/client'
import type { StudyExercise, StudyLesson, StudyRecommendations, StudySummary } from '../api/types'
import i18n from '../i18n'
import { ExerciseView } from './ExerciseView'
import { LessonPage } from './LessonPage'
import { SectionView } from './SectionView'
import { StudyPage } from './StudyPage'
import { legalMoves } from './StudyBoard'
import { reasonText } from './text'

const T = (en: string) => ({ vi: `${en} (vi)`, en })
const BASE = { lesson_id: 'l', key: false, hint: T('Use the king'), checked: 'tablebase' as const, last_score: null }
const WDL: StudyExercise = { ...BASE, id: 'l.w', type: 'wdl', prompt: T('Result?'), fen: '8/8/8/4k3/8/4K3/4P3/8 w - - 0 1', side: 'white' }
const LINE: StudyExercise = {
  ...BASE, id: 'l.line', type: 'line', prompt: T('Play it'), hint: null, side: 'white', lead: [], user_moves: 3,
  fen: 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1', name: 'Italian Game',
}
const PROGRESS = { score: 0, done: 0, total: 6, state: 'new' as const, needs_review: false }
const SUMMARY: StudySummary = {
  topics: [
    { topic: 'openings', score: 0, lessons: 0, started: 0, completed: 0, mastered: 0 },
    { topic: 'rook_endgame', score: 40, lessons: 1, started: 1, completed: 0, mastered: 0 },
  ],
  lessons: [
    { id: 'rook-lucena', topic: 'rook_endgame', level: 2, title: T('Lucena'), intro: T('i'), draft: true, openings: [], repertoire_times: 0, progress: PROGRESS, impact: null },
  ],
  due_count: 2,
  activity: { week_exercises: 3, week_minutes: 5, reviews: 0, review_rate: null },
  history: [],
  mastery: { score: 80, days: 7 },
}
const RECS: StudyRecommendations = {
  personalized: true,
  games: 100,
  items: [
    {
      lesson_id: 'rook-lucena', topic: 'rook_endgame', level: 2, title: T('Lucena'), progress: PROGRESS, prerequisite_for: null,
      reasons: [{ kind: 'positions', count: 4, examples: [{ game_id: 7, ply: 81 }] }],
    },
  ],
}

describe('Study', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
  })
  afterEach(() => vi.restoreAllMocks())

  it('parses study routes', () => {
    expect(parseRoute('#/study')).toEqual({ page: 'study' })
    expect(parseRoute('#/study/rook-lucena')).toEqual({ page: 'study', lesson: 'rook-lucena' })
  })

  it('lists every promotion piece', () => {
    expect(legalMoves('7k/3P4/4K3/8/8/8/8/8 w - - 0 1', 'd7', 'd8').sort()).toEqual(['d7d8b', 'd7d8n', 'd7d8q', 'd7d8r'])
    expect(legalMoves('7k/3P4/4K3/8/8/8/8/8 w - - 0 1', 'd7', 'd6')).toEqual([])
  })

  it('plays a branch, shows its outcome and links the source of an aside', async () => {
    const fen = '8/3k4/8/8/3PK3/8/8/8 w - - 0 1'
    const user = userEvent.setup()
    render(
      <SectionView
        section={{
          title: T('Section'), body: T('Body'), fen, orientation: 'white',
          steps: [{ uci: 'e4d5', san: 'Kd5', fen, note: T('Take the opposition') }],
          branches: [{ moves: ['d5', 'Kf4'], outcome: 'draw', body: T('Too early'), steps: [{ uci: 'd4d5', san: 'd5', fen }] }],
          asides: [{ kind: 'story', title: T('Name'), body: T('Origin'), sources: [{ title: 'Book', url: 'https://example.org/' }] }],
        }}
      />,
    )
    await user.click(screen.getByRole('button', { name: 'Kd5' }))
    expect(screen.getByText('Take the opposition')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /d5, Kf4.*Draw/ }))
    expect(screen.getByText('Too early')).toBeInTheDocument()
    expect(screen.queryByText('Take the opposition')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Book' })).toHaveAttribute('href', 'https://example.org/')
  })

  it('opens a lesson on the overview, then moves on to the theory', async () => {
    const lesson: StudyLesson = {
      id: 'opening-x', topic: 'openings', level: 1, title: T('X'), intro: T('Intro'), sources: ['s'], draft: false, requires: [],
      overview: {
        about: T('Big picture'), white: T('Push d4'), black: T('Push d5'), strengths: [T('Fast castling')],
        weaknesses: [T('Loose e4')], principles: [T('Hold e4 first')], fen: null, orientation: 'white',
      },
      sections: [{ title: T('First section'), body: T('Body'), fen: null, steps: [], orientation: 'white', branches: [], asides: [] }],
      exercises: [WDL], progress: PROGRESS,
    }
    vi.spyOn(api, 'studyLesson').mockResolvedValue(lesson)
    const user = userEvent.setup()
    render(<LessonPage id="opening-x" />)
    expect(await screen.findByText('Big picture')).toBeInTheDocument()
    for (const text of ['Push d4', 'Push d5', 'Fast castling', 'Loose e4', 'Hold e4 first']) {
      expect(screen.getByText(text)).toBeInTheDocument()
    }
    expect(screen.queryByText('First section')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Go to the lesson' }))
    expect(screen.getByText('First section')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Overview' }))
    expect(screen.getByText('Big picture')).toBeInTheDocument()
  })

  it('shows recommendations with their reason and game link, and dismisses them', async () => {
    vi.spyOn(api, 'study').mockResolvedValue(SUMMARY)
    const load = vi.spyOn(api, 'studyRecommendations').mockResolvedValue(RECS)
    const dismiss = vi.spyOn(api, 'dismissLesson').mockResolvedValue({ dismissed_until: 'x' })
    const user = userEvent.setup()
    render(<StudyPage />)
    expect(await screen.findByText(/You went wrong 4 times/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'see game 1' })).toHaveAttribute('href', '#/games/7?ply=81')
    expect(screen.getByText(/2 exercises due/)).toBeInTheDocument()
    expect(screen.queryByText('Chess openings')).not.toBeInTheDocument() // chủ đề chưa có bài thì ẩn
    await user.click(screen.getByRole('button', { name: 'Not now' }))
    expect(dismiss).toHaveBeenCalledWith('rook-lucena')
    await waitFor(() => expect(load).toHaveBeenCalledTimes(2))
  })

  it('formats reasons with the numbers from the backend', () => {
    const text = reasonText(i18n.t, { kind: 'opening_result', family: 'Caro-Kann Defense', color: 'black', games: 13, score: 0.31, examples: [] })
    expect(text).toBe('Caro-Kann Defense (Black): 31% score in 13 games')
  })

  it('grades a win/draw/loss answer and passes the hint flag', async () => {
    const answer = vi.spyOn(api, 'studyAnswer').mockResolvedValue({ correct: true, final: true, solution: 'draw', explanation: T('Because'), score: 0.5 })
    const user = userEvent.setup()
    render(<ExerciseView exercise={WDL} source="review" next={<button>go on</button>} />)
    expect(screen.queryByText('go on')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Hint' }))
    expect(screen.getByText('Use the king')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Draw' }))
    expect(answer).toHaveBeenCalledWith('l.w', expect.objectContaining({ answer: 'draw', hint: true, tries: 1, source: 'review' }))
    expect(await screen.findByText('Because')).toBeInTheDocument()
    expect(screen.getByText(/half a point/)).toBeInTheDocument()
    expect(screen.getByText('go on')).toBeInTheDocument()
  })

  it('plays a line: another theory move is not an error, then the right move goes on', async () => {
    const step = { reason: null, good_moves: [], method: null, notes: [], explanation: null }
    const move = vi
      .spyOn(api, 'studyMove')
      .mockResolvedValueOnce({ ...step, status: 'other_theory', move_san: 'd4', reply: null })
      .mockResolvedValueOnce({ ...step, status: 'continue', move_san: 'e4', reply: { uci: 'e7e5', san: 'e5' } })
      .mockResolvedValueOnce({ ...step, status: 'failed', reason: 'off_line', move_san: 'a3', reply: null, good_moves: ['Nf3'], score: 0 })
    const user = userEvent.setup()
    const { container } = render(<ExerciseView exercise={LINE} source="lesson" next={null} />)
    const click = async (sq: string) => user.click(container.querySelector(`[data-square="${sq}"]`)!)
    await click('d2')
    await click('d4')
    expect(await screen.findByText(/d4 is also theory/)).toBeInTheDocument()
    await click('e2')
    await click('e4')
    expect(await screen.findByText('Your move')).toBeInTheDocument()
    await click('a2')
    await click('a3')
    expect(await screen.findByText('Better: Nf3.')).toBeInTheDocument()
    expect(move).toHaveBeenLastCalledWith('l.line', expect.objectContaining({ moves: ['e2e4', 'e7e5'], move: 'a2a3', tries: 1 }))
  })
})
