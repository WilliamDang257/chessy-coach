import { fireEvent, render, screen, waitFor, within, act } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { parseRoute } from '../App'
import { api } from '../api/client'
import type { OpeningCharacter, QuizQuestion, StudyExercise, StudyLesson, StudyLessonSummary, StudyRecommendations, StudySummary } from '../api/types'
import i18n from '../i18n'
import { CoordinatesPage } from './CoordinatesPage'
import { ExerciseView } from './ExerciseView'
import { LessonPage } from './LessonPage'
import { QuizPage } from './QuizPage'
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
    { id: 'rook-lucena', topic: 'rook_endgame', level: 2, title: T('Lucena'), intro: T('i'), draft: true, openings: [], opening: null, repertoire_times: 0, cover: { fen: '8/8/8/4k3/8/4K3/4P3/8 w - - 0 1', orientation: 'white' }, progress: PROGRESS, impact: null },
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

const DRILLS = { quiz_count: 2, coords_seconds: [30, 60], stats: [{ kind: 'coords' as const, variant: '30-white', plays: 1, best: 9, correct: 9, total: 10 }] }
const QUESTION: QuizQuestion = {
  id: 'why~x~s0.1~1', kind: 'why', topic: 'openings', lesson_id: 'opening-x', lesson_title: T('X'), side: 'black', prompt: null,
  fen: 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1', last_move: 'e2e4', line: ['e4'], params: { move: 'e4' },
  choices: [{ id: '0', text: T('Takes the centre') }, { id: '1', text: T('Guards the king') }],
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

  it('groups openings by family and filters by first move and character', async () => {
    const opening = (id: string, group: string, color: 'white' | 'black', first_move: string, character: OpeningCharacter): StudyLessonSummary => ({
      ...SUMMARY.lessons[0], id, topic: 'openings', title: T(id), openings: [{ families: [group], color }], opening: { group, first_move, character },
    })
    vi.spyOn(api, 'study').mockResolvedValue({
      ...SUMMARY,
      topics: [{ ...SUMMARY.topics[1], topic: 'openings', lessons: 3 }],
      lessons: [
        opening('Ruy W', 'Ruy Lopez', 'white', 'e4', 'open'),
        opening('Ruy B', 'Ruy Lopez', 'black', 'e4', 'open'),
        opening('KID', "King's Indian Defense", 'black', 'd4', 'semi_closed'),
      ],
    })
    vi.spyOn(api, 'studyRecommendations').mockResolvedValue({ ...RECS, items: [] })
    vi.spyOn(api, 'studyDrills').mockResolvedValue(DRILLS)
    const user = userEvent.setup()
    render(<StudyPage />)
    const ruy = (await screen.findByRole('heading', { name: /Ruy Lopez/ })).closest('section')!
    expect(within(ruy).getAllByRole('link').map((a) => a.textContent)).toEqual(['Ruy W', 'Ruy B'])
    await user.click(screen.getByRole('button', { name: '1.d4' }))
    expect(screen.queryByText('Ruy W')).not.toBeInTheDocument()
    expect(screen.getByText('KID')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Open Game' }))
    expect(screen.getByText('No lessons match these filters.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect(screen.getByText('Ruy B')).toBeInTheDocument()
  })

  it('runs a mixed quiz, links the missed lesson and saves the round', async () => {
    vi.spyOn(api, 'studyDrills').mockResolvedValue(DRILLS)
    const quiz = vi.spyOn(api, 'studyQuiz').mockResolvedValue({ questions: [QUESTION, { ...QUESTION, id: 'q2' }] })
    vi.spyOn(api, 'studyQuizAnswer').mockImplementation((_, choice) =>
      Promise.resolve({ correct: choice === '0', answer: '0', explanation: T('Because e4') }))
    const save = vi.spyOn(api, 'saveDrill').mockResolvedValue({ best: 1, record: false })
    const user = userEvent.setup()
    render(<QuizPage />)
    await user.click(screen.getByRole('button', { name: 'Middlegame' }))
    await user.click(await screen.findByRole('button', { name: 'Start 2 questions' }))
    expect(quiz).toHaveBeenCalledWith(['middlegame'])
    expect(await screen.findByText(/White has just played e4/)).toBeInTheDocument()
    expect(screen.queryByText('Because e4')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Guards the king/ }))
    expect(await screen.findByText('Because e4')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Next question' })).toHaveFocus()
    await user.keyboard('{Enter}')
    await user.keyboard('1') // chọn bằng phím số
    await user.click(await screen.findByRole('button', { name: 'See the result' }))
    expect(screen.getByText('1/2 correct')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'X' })).toHaveAttribute('href', '#/study/opening-x')
    expect(save).toHaveBeenCalledWith(expect.objectContaining({ kind: 'quiz', variant: 'middlegame', correct: 1, total: 2 }))
  })

  it('scores clicks on the asked square until time runs out', async () => {
    vi.spyOn(api, 'studyDrills').mockResolvedValue(DRILLS)
    const save = vi.spyOn(api, 'saveDrill').mockResolvedValue({ best: 2, record: true })
    const { container } = render(<CoordinatesPage />)
    expect(await screen.findByText('Best: 9 squares')).toBeInTheDocument()
    vi.useFakeTimers()
    try {
      fireEvent.click(screen.getByRole('button', { name: 'Start' }))
      const target = () => container.querySelector('.study-target')!.textContent
      const click = (sq: string) => fireEvent.click(container.querySelector(`[data-square="${sq}"]`)!)
      click(target())
      click(target())
      click(target() === 'a1' ? 'h8' : 'a1')
      expect(screen.getByText('2 right')).toBeInTheDocument()
      expect(screen.getByText('1 wrong')).toBeInTheDocument()
      await act(() => vi.advanceTimersByTimeAsync(30_200))
    } finally {
      vi.useRealTimers()
    }
    expect(save).toHaveBeenCalledTimes(1)
    expect(save).toHaveBeenCalledWith({ kind: 'coords', variant: '30-white', correct: 2, total: 3, seconds: 30 })
    expect(await screen.findByText('New best!')).toBeInTheDocument()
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
