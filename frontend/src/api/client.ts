import type {
  DrillResultInput,
  QuizAnswer,
  QuizQuestion,
  ApiKeyCheck,
  AttemptResult,
  CardAnswer,
  ChatEvent,
  ChatProvider,
  ChatSettings,
  ChatSettingsUpdate,
  GameChat,
  ChatPack,
  CoachRules,
  DrillInput,
  DrillResult,
  MindsetLabel,
  DueCards,
  ExplainDepth,
  Explanation,
  GameBookmark,
  GameDetail,
  GameDigest,
  GameList,
  GapAnalysis,
  Goal,
  GoalInput,
  Health,
  ImproveData,
  ProfileData,
  MoveNote,
  PlanFocusInput,
  RepertoireNode,
  WeeklyPlan,
  ImportResult,
  PuzzleSet,
  PuzzleStoreStatus,
  SessionNote,
  StudyAnswer,
  StudyAttemptInput,
  StudyDrills,
  StudyExercise,
  StudyLesson,
  StudyMove,
  StudyRecommendations,
  StudySummary,
  Settings,
  BenchmarkStatus,
  BenchmarkTable,
  BenchmarkTimeClass,
  SettingsUpdate,
  SyncStatus,
  ThemeRating,
  TipsParams,
  UpdateInfo,
  UpdateStatus,
} from './types'

/** Lỗi theo định dạng chung của backend: {"error": {code, message, details}}. */
export class ApiError extends Error {
  readonly code: string
  readonly status: number
  readonly details?: unknown

  constructor(code: string, message: string, status: number, details?: unknown) {
    super(message)
    this.code = code
    this.status = status
    this.details = details
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  // Xác thực bằng cookie HttpOnly cc_token (cửa sổ app nhận qua /auth?token=...).
  const resp = await fetch(path, {
    method,
    credentials: 'same-origin',
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const text = await resp.text()
  const data: unknown = text ? JSON.parse(text) : null
  if (!resp.ok) {
    const err = (data as { error?: { code?: string; message?: string; details?: unknown } } | null)?.error
    throw new ApiError(err?.code ?? `http_${resp.status}`, err?.message ?? resp.statusText, resp.status, err?.details)
  }
  return data as T
}

/** Hỏi một câu trong chat của app: đọc luồng NDJSON, gọi `onEvent` cho từng sự kiện. */
async function askChat(
  gameId: number,
  body: { text: string; session_id?: string; ply?: number },
  onEvent: (event: ChatEvent) => void,
): Promise<void> {
  const resp = await fetch(`/api/games/${gameId}/chat`, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!resp.ok || !resp.body) {
    const err = ((await resp.json().catch(() => null)) as { error?: { code?: string; message?: string } } | null)?.error
    throw new ApiError(err?.code ?? `http_${resp.status}`, err?.message ?? resp.statusText, resp.status)
  }
  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    buffer += decoder.decode(value, { stream: !done })
    const lines = buffer.split('\n')
    buffer = lines.pop() ?? ''
    for (const line of lines) if (line) onEvent(JSON.parse(line) as ChatEvent)
    if (done) return
  }
}

export const api = {
  chatSettings: () => request<ChatSettings>('GET', '/api/chat/settings'),
  saveChatSettings: (update: ChatSettingsUpdate) => request<ChatSettings>('PUT', '/api/chat/settings', update),
  saveChatKey: (provider: ChatProvider, api_key: string) =>
    request<ChatSettings>('PUT', '/api/chat/key', { provider, api_key }),
  checkChatKey: () => request<ApiKeyCheck>('POST', '/api/chat/key/check'),
  gameChat: (gameId: number) => request<GameChat>('GET', `/api/games/${gameId}/chat`),
  askChat,
  /** Mẫu câu lệnh dùng cho một ván (cùng nội dung với mẫu trong Claude Desktop). */
  chatPrompts: async (lang: 'vi' | 'en') => {
    type Prompt = { name: string; title: string; text: string; arguments: { name: string; required?: boolean }[] }
    const { prompts } = await request<{ prompts: Prompt[] }>('GET', `/api/tools?lang=${lang}`)
    return prompts.filter((p) => p.arguments.some((a) => a.name === 'game_id'))
  },
  stopChat: () => request<{ stopping: boolean }>('POST', '/api/chat/stop'),
  deleteChat: (sessionId: string) => request<{ deleted: boolean }>('DELETE', `/api/chat/sessions/${sessionId}`),
  installClaudeExtension: () => request<{ path: string; opened: boolean }>('POST', '/api/coach/claude-extension'),
  health: () => request<Health>('GET', '/api/health'),
  updates: (refresh = false) => request<UpdateInfo>('GET', `/api/updates${refresh ? '?refresh=true' : ''}`),
  updateStatus: () => request<UpdateStatus>('GET', '/api/updates/status'),
  installUpdate: () => request<{ started: boolean; version: string }>('POST', '/api/updates/install'),
  games: (
    params: {
      limit?: number
      offset?: number
      platform?: string
      bookmarked?: boolean
      result?: 'win' | 'draw' | 'loss'
      color?: 'white' | 'black'
      q?: string
      excludeTimeClasses?: string[]
    } = {},
  ) => {
    const { excludeTimeClasses = [], ...rest } = params
    const q = new URLSearchParams()
    for (const [k, v] of Object.entries(rest)) if (v !== undefined) q.set(k, String(v))
    for (const tc of excludeTimeClasses) q.append('exclude_time_class', tc)
    const qs = q.toString()
    return request<GameList>('GET', `/api/games${qs ? `?${qs}` : ''}`)
  },
  game: (id: number) => request<GameDetail>('GET', `/api/games/${id}`),
  importPgn: (pgn: string, color?: 'white' | 'black') =>
    request<ImportResult>('POST', '/api/games/import', color ? { pgn, color } : { pgn }),
  explain: (id: number, ply: number, depth: ExplainDepth) =>
    request<Explanation>('GET', `/api/games/${id}/explain?ply=${ply}&depth=${depth}`),
  digest: (id: number, lang: string) => request<GameDigest>('GET', `/api/games/${id}/digest?lang=${lang}`),
  chatPack: (id: number, lang: string, ply?: number) =>
    request<ChatPack>('GET', `/api/games/${id}/chat-pack?lang=${lang}${ply ? `&ply=${ply}` : ''}`),
  notes: (id: number) => request<SessionNote[]>('GET', `/api/games/${id}/notes`),
  moveNotes: (id: number) => request<MoveNote[]>('GET', `/api/games/${id}/move-notes`),
  saveMoveNote: (id: number, ply: number, body: Pick<MoveNote, 'intent' | 'confidence' | 'text'>) =>
    request<MoveNote>('PUT', `/api/games/${id}/move-notes/${ply}`, body),
  deleteMoveNote: (id: number, ply: number) => request<{ deleted: boolean }>('DELETE', `/api/games/${id}/move-notes/${ply}`),
  coachRules: (lang: string) => request<CoachRules>('GET', `/api/coach/rules?lang=${lang}`),
  saveBookmark: (id: number, note = '') => request<GameBookmark>('PUT', `/api/games/${id}/bookmark`, { note }),
  deleteBookmark: (id: number) => request<{ deleted: boolean }>('DELETE', `/api/games/${id}/bookmark`),
  reanalyze: (id: number) => request<{ queued: boolean }>('POST', `/api/games/${id}/analyze`),
  settings: () => request<Settings>('GET', '/api/settings'),
  benchmarkStatus: () => request<BenchmarkStatus>('GET', '/api/benchmark/status'),
  benchmarks: (timeClass: BenchmarkTimeClass) =>
    request<BenchmarkTable>('GET', `/api/benchmarks?time_class=${encodeURIComponent(timeClass)}`),
  tipsParams: () => request<TipsParams>('GET', '/api/tips/params'),
  goals: () => request<Goal[]>('GET', '/api/goals'),
  createGoal: (goal: GoalInput) => request<Goal>('POST', '/api/goals', goal),
  goalGap: (id: number) => request<GapAnalysis>('GET', `/api/goals/${id}/gap`),
  abandonGoal: (id: number) => request<unknown>('DELETE', `/api/goals/${id}`),
  mindsetFeedback: (id: number, body: { verdict: 'confirm' | 'reject' | 'relabel' | null; label?: string | null; note?: string | null }) =>
    request<{ id: number; mindset: MindsetLabel | null; mindset_feedback: 'confirm' | 'reject' | 'relabel' | null; mindset_user_label: MindsetLabel | null; mindset_user_note: string | null }>('POST', `/api/mistakes/${id}/mindset-feedback`, body),
  drill: (cardId: number, body: DrillInput) => request<DrillResult>('POST', `/api/training/${cardId}/drill`, body),
  study: () => request<StudySummary>('GET', '/api/study'),
  studyRecommendations: () => request<StudyRecommendations>('GET', '/api/study/recommendations'),
  studyQuiz: (topics: string[]) => {
    const qs = topics.map((x) => `topics=${x}`).join('&')
    return request<{ questions: QuizQuestion[] }>('GET', `/api/study/quiz${qs && `?${qs}`}`)
  },
  studyQuizAnswer: (id: string, choice: string | null) =>
    request<QuizAnswer>('POST', '/api/study/quiz/answer', { id, choice }),
  studyDrills: () => request<StudyDrills>('GET', '/api/study/drills'),
  saveDrill: (body: DrillResultInput) => request<{ best: number; record: boolean }>('POST', '/api/study/drills', body),
  studyDue: () => request<{ due_count: number; exercises: StudyExercise[] }>('GET', '/api/study/due'),
  studyLesson: (id: string) => request<StudyLesson>('GET', `/api/study/lessons/${id}`),
  dismissLesson: (id: string) => request<{ dismissed_until: string }>('POST', `/api/study/lessons/${id}/dismiss`),
  studyAnswer: (id: string, body: StudyAttemptInput & { answer: string | null }) =>
    request<StudyAnswer>('POST', `/api/study/exercises/${id}/answer`, body),
  studyMove: (id: string, body: StudyAttemptInput & { moves: string[]; move: string }) =>
    request<StudyMove>('POST', `/api/study/exercises/${id}/move`, body),
  improve: () => request<ImproveData>('GET', '/api/improve'),
  profile: (params: { platform?: string; time_class?: string; games?: string } = {}) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][]).toString()
    return request<ProfileData>('GET', `/api/profile${qs ? `?${qs}` : ''}`)
  },
  planProposal: (goalId: number) => request<{ focus: PlanFocusInput[] }>('GET', `/api/goals/${goalId}/plan/proposal`),
  savePlan: (goalId: number, focus: PlanFocusInput[]) => request<WeeklyPlan>('PUT', `/api/goals/${goalId}/plan`, { focus }),
  setRepertoireStatus: (id: number, status: 'pinned' | 'removed' | null) =>
    request<RepertoireNode>('PUT', `/api/repertoire/${id}`, { status }),
  saveSettings: (update: SettingsUpdate) => request<Settings>('PUT', '/api/settings', update),
  syncNow: (platform?: 'chesscom' | 'lichess') =>
    request<{ queued: string[]; already_running: string[] }>(
      'POST',
      `/api/sync${platform ? `?platform=${platform}` : ''}`,
    ),
  syncStatus: () => request<SyncStatus>('GET', '/api/sync/status'),
  puzzleStatus: () => request<PuzzleStoreStatus>('GET', '/api/puzzles/status'),
  importPuzzles: () => request<PuzzleStoreStatus & { started: boolean }>('POST', '/api/puzzles/import', {}),
  puzzles: (params: { themes?: string[]; exclude?: string[]; rating_min?: number; rating_max?: number; count?: number }) => {
    const q = new URLSearchParams()
    if (params.themes?.length) q.set('themes', params.themes.join(','))
    if (params.exclude?.length) q.set('exclude', params.exclude.join(','))
    for (const k of ['rating_min', 'rating_max', 'count'] as const) if (params[k] !== undefined) q.set(k, String(params[k]))
    const qs = q.toString()
    return request<PuzzleSet>('GET', `/api/puzzles${qs ? `?${qs}` : ''}`)
  },
  puzzleAttempt: (id: string, body: { solved: boolean; revealed?: boolean; seconds?: number }) =>
    request<AttemptResult>('POST', `/api/puzzles/${id}/attempt`, body),
  puzzleRatings: () => request<ThemeRating[]>('GET', '/api/puzzles/ratings'),
  dueCards: (limit?: number) => request<DueCards>('GET', `/api/training/due${limit ? `?limit=${limit}` : ''}`),
  answerCard: (id: number, body: { correct: boolean; rating?: 'hard' | 'good' | 'easy'; seconds?: number }) =>
    request<CardAnswer>('POST', `/api/training/${id}/answer`, body),
  addCard: (gameId: number, ply: number) =>
    request<{ card_id: number }>('POST', '/api/training/cards', { game_id: gameId, ply }),
  suspendCard: (id: number) => request<unknown>('DELETE', `/api/training/${id}`),
  setView: (view: { kind: 'game' | 'puzzle' | 'analysis'; ref_id?: string; ply?: number; fen: string }) =>
    request<unknown>('PUT', '/api/view/current', view),
}
