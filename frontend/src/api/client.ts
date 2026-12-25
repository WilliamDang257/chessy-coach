import type {
  AttemptResult,
  CardAnswer,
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

export const api = {
  health: () => request<Health>('GET', '/api/health'),
  updates: (refresh = false) => request<UpdateInfo>('GET', `/api/updates${refresh ? '?refresh=true' : ''}`),
  updateStatus: () => request<UpdateStatus>('GET', '/api/updates/status'),
  installUpdate: () => request<{ started: boolean; version: string }>('POST', '/api/updates/install'),
  games: (
    params: { limit?: number; offset?: number; platform?: string; bookmarked?: boolean; excludeTimeClasses?: string[] } = {},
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
