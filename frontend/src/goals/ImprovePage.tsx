import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { ImproveData, MindsetProfile, PlanFocusInput, StudyLessonSummary, StudyRecommendation, Weakness, WeeklyPlan } from '../api/types'
import { errorText } from '../lib/errors'
import { moveNumberLabel } from '../lib/game'
import { formatMetric } from '../lib/metrics'
import { Stat } from '../lib/Stat'
import { local } from '../study/text'
import { metricLabel } from './GoalsPage'
import { RepertoireSection } from './RepertoireSection'

function puzzleLink(themes: string[]): string {
  return themes.length ? `#/puzzles?themes=${themes.join(',')}` : '#/puzzles'
}

/** Bài Study được gợi ý thuộc cùng giai đoạn với điểm yếu. */
function lessonFor(w: Weakness, lessons: StudyRecommendation[]): StudyRecommendation | undefined {
  const opening = w.phase === 'opening' || ['theory_depth', 'wp_end_of_opening', 'repertoire_recall'].includes(w.metric)
  if (opening) return lessons.find((l) => l.topic === 'openings')
  const endgame = w.phase === 'endgame' || w.metric === 'conversion_rate'
  return endgame ? lessons.find((l) => l.topic !== 'openings') : undefined
}

function WeaknessItem({ w, rank, lessons }: { w: Weakness; rank: number; lessons: StudyRecommendation[] }) {
  const { t, i18n } = useTranslation()
  const lesson = lessonFor(w, lessons)
  return (
    <li className="weakness">
      <span className="rank" aria-hidden="true">{rank}</span>
      <div>
        <strong>{metricLabel(t, w)}</strong>
        <p className="weakness-facts">
          {w.value !== undefined && (
            <span className="pill">{t('improve.you')} {formatMetric(w.metric, w.value)}</span>
          )}
          {w.band_median !== undefined && (
            <span className="pill">{t('improve.band')} {formatMetric(w.metric, w.band_median)}</span>
          )}
          {w.count !== undefined && <span className="pill">{t('improve.count', { n: w.count, games: w.sample_games })}</span>}
        </p>
        {w.focus_topics.length > 0 && (
          <p className="muted small">{t('improve.motifs')}: {w.focus_topics.map((m) => t(`motif.${m}`, m)).join(', ')}</p>
        )}
        {w.examples.length > 0 && (
          <p className="small">
            {w.examples.map((e, i) => (
              <span key={`${e.game_id}-${e.ply}`}>
                {i > 0 && ' · '}
                <a href={`#/games/${e.game_id}?ply=${e.ply}`}>
                  {t('improve.example', { move: moveNumberLabel(e.ply), opponent: e.opponent ?? '?', date: e.played_at.slice(0, 10) })}
                </a>
              </span>
            ))}
          </p>
        )}
        <div className="study-actions">
          <a className="button sm" href={puzzleLink(w.puzzle_themes)} title={w.puzzle_themes.join(' + ')}>{t('improve.practice')}</a>
          {lesson && (
            <a className="button sm" href={`#/study/${lesson.lesson_id}`}>
              {t('study.improveLesson', { title: local(lesson.title, i18n.language) })}
            </a>
          )}
        </div>
      </div>
    </li>
  )
}

function PlanEditor({ plan, onSaved, onCancel }: { plan: WeeklyPlan; onSaved: (p: WeeklyPlan) => void; onCancel: () => void }) {
  const { t } = useTranslation()
  const [focus, setFocus] = useState<PlanFocusInput[]>(() =>
    plan.focus.map(({ metric, phase, puzzle_themes, suggested_count }) => ({ metric, phase, puzzle_themes, suggested_count })),
  )
  const [error, setError] = useState<string | null>(null)
  const total = focus.reduce((s, f) => s + f.suggested_count, 0)

  const save = async () => {
    try {
      onSaved(await api.savePlan(plan.goal_id, focus))
    } catch (e) {
      setError(errorText(t, e))
    }
  }
  return (
    <div className="plan-editor">
      {focus.map((f, i) => (
        <div key={`${f.metric}-${f.phase}`} className="row">
          <span>{metricLabel(t, f)}</span>
          <input
            type="number"
            min={0}
            max={1000}
            aria-label={t('improve.count_input')}
            value={f.suggested_count}
            onChange={(e) => setFocus(focus.map((x, j) => (j === i ? { ...x, suggested_count: Number(e.target.value) } : x)))}
          />
          <button className="link" disabled={focus.length === 1} onClick={() => setFocus(focus.filter((_, j) => j !== i))}>
            {t('improve.remove')}
          </button>
        </div>
      ))}
      <p className="muted small">
        {t('improve.editTotal', { n: total, minutes: Math.round(total * plan.budget.minutes_per_puzzle), budget: plan.budget.puzzle_minutes })}
      </p>
      <button onClick={() => void save()}>{t('common.save')}</button>{' '}
      <button className="link" onClick={onCancel}>{t('common.cancel')}</button>
      {error && <p className="error">{error}</p>}
    </div>
  )
}

function PlanSection({ plan, onChange }: { plan: WeeklyPlan; onChange: (p: WeeklyPlan) => void }) {
  const { t } = useTranslation()
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const b = plan.budget

  const repropose = async () => {
    try {
      const proposal = await api.planProposal(plan.goal_id)
      if (proposal.focus.length) onChange(await api.savePlan(plan.goal_id, proposal.focus))
    } catch (e) {
      setError(errorText(t, e))
    }
  }
  return (
    <section>
      <h3>{t('improve.planTitle')}</h3>
      <p className="muted small">
        {t('improve.week', { date: plan.week_start })} · {t(`improve.author.${plan.author}`, plan.author)} ·{' '}
        {t('improve.budget', { total: b.minutes_per_week, review: b.review_minutes, puzzles: b.puzzle_minutes, max: b.max_puzzles })}
      </p>
      {plan.note && <p className="notice">{plan.note}</p>}
      {editing ? (
        <PlanEditor
          plan={plan}
          onCancel={() => setEditing(false)}
          onSaved={(p) => {
            setEditing(false)
            onChange(p)
          }}
        />
      ) : (
        <>
          <ol className="plan-focus">
            {plan.focus.map((f) => (
              <li key={f.rank}>
                <strong>{metricLabel(t, f)}</strong>
                <span className="muted small">{f.puzzle_themes.length ? f.puzzle_themes.join(' + ') : t('improve.anyTheme')}</span>
                <progress
                  max={Math.max(f.suggested_count, 1)}
                  value={Math.min(f.done_count, f.suggested_count)}
                  aria-label={t('improve.done', { done: f.done_count, total: f.suggested_count })}
                />
                <span className="small">{t('improve.done', { done: f.done_count, total: f.suggested_count })}</span>
                <span className="muted small">
                  {t('improve.rating', { group: t(`puzzles.group.${f.rating_group}`), rating: f.puzzle_rating })}
                </span>
                <a className={f.rank === plan.focus[0].rank ? 'button primary' : 'button'} href={puzzleLink(f.puzzle_themes)}>
                  {t('improve.practice')}
                </a>
              </li>
            ))}
          </ol>
          <div className="study-actions">
            <button className="sm" onClick={() => setEditing(true)}>{t('improve.edit')}</button>
            <button className="sm" onClick={() => void repropose()}>{t('improve.repropose')}</button>
          </div>
        </>
      )}
      {error && <p className="error">{error}</p>}
    </section>
  )
}

function MindsetSection({ profile }: { profile: MindsetProfile }) {
  const { t } = useTranslation()
  const enough = profile.labels.filter((l) => l.enough)
  const pending = profile.labels.filter((l) => !l.enough)
  const d = profile.drills
  const rate = (x: { ok: number; total: number }) => (x.total ? `${x.ok}/${x.total}` : '—')
  return (
    <section>
      <h3>{t('improve.mindsetTitle')}</h3>
      <p className="muted small">{t('improve.mindsetIntro', { games: profile.games, mistakes: profile.mistakes, min: profile.min_count })}</p>
      {enough.length === 0 && <p>{t('improve.mindsetNone')}</p>}
      <ul className="habits">
        {enough.map((l) => (
          <li key={l.label}>
            <span>{t('improve.mindsetLine', { pct: Math.round(l.share * 100), name: t(`mindsetName.${l.label}`) })}</span>
            <span className="share-bar"><span style={{ width: `${Math.round(l.share * 100)}%` }} /></span>
            {l.puzzle_themes === null ? (
              <span className="muted small">{t('improve.mindsetReview')}</span>
            ) : (
              <a className="small" href={puzzleLink(l.puzzle_themes)}>{t('improve.practice')}</a>
            )}
          </li>
        ))}
      </ul>
      {pending.length > 0 && (
        <p className="muted small">
          {t('improve.mindsetPending')}{' '}
          {pending.map((l) => `${t(`mindsetName.${l.label}`)} (${l.evidence}/${profile.min_count})`).join(', ')}
        </p>
      )}
      <p className="small">
        {d.count > 0
          ? t('improve.drillStats', { n: d.count, threat: rate(d.threat), candidates: rate(d.candidates), safety: rate(d.safety) })
          : t('improve.drillNone')}{' '}
        <a href="#/review">{t('improve.startReview')}</a>
      </p>
      {profile.rule_feedback.length > 0 && (
        <p className="muted small">
          {t('improve.ruleFeedback')}{' '}
          {profile.rule_feedback.map((r) => `${t(`mindsetName.${r.label}`)} ${Math.round(r.wrong_rate * 100)}%`).join(', ')}
        </p>
      )}
    </section>
  )
}

export function ImprovePage() {
  const { t } = useTranslation()
  const [data, setData] = useState<ImproveData | null>(null)
  const [recs, setRecs] = useState<StudyRecommendation[]>([])
  const [lessons, setLessons] = useState<StudyLessonSummary[]>([])
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    api.improve().then(setData, (e: unknown) => setError(errorText(t, e)))
  }, [t])
  useEffect(load, [load])
  useEffect(() => {
    // Link tới bài học là phần phụ: lỗi thì chỉ không hiện link.
    api.studyRecommendations().then((r) => setRecs(r.items), () => {})
    api.study().then((r) => setLessons(r.lessons), () => {})
  }, [])

  if (error) return <p className="error">{error}</p>
  if (!data) return <p className="muted">{t('common.loading')}</p>
  const { goal, plan, weaknesses: weak, review } = data
  const done = plan?.focus.reduce((n, f) => n + Math.min(f.done_count, f.suggested_count), 0) ?? 0
  const target = plan?.focus.reduce((n, f) => n + f.suggested_count, 0) ?? 0
  return (
    <div className="improve">
      <header className="page-head">
        <h2>{t('improve.title')}</h2>
        <p className="muted">{t('improve.intro')}</p>
      </header>
      {!goal && (
        <p className="notice">
          {t('improve.noGoal')} <a href="#/goals">{t('nav.goals')}</a>
        </p>
      )}
      {!data.puzzles_imported && (
        <p className="notice">
          {t('improve.noPuzzles')} <a href="#/puzzles">{t('nav.puzzles')}</a>
        </p>
      )}
      <div className="stats">
        {goal && <Stat value={`${goal.current_elo ?? '?'} → ${goal.target_elo}`} label={t('improve.stats.goal')} />}
        {plan && <Stat value={`${done}/${target}`} label={t('improve.stats.puzzles')} />}
        <Stat value={review.due_count} label={t('improve.stats.due')} />
        <Stat value={data.repertoire.weak} label={t('improve.stats.repertoire')} />
      </div>
      {plan && <PlanSection plan={plan} onChange={(p) => setData({ ...data, plan: p })} />}
      <div className="improve-grid">
        {weak && (
          <section>
            <h3>{t('improve.weakTitle')}</h3>
            {weak.insufficient_data?.map((r) => (
              <p key={r.reason} className="muted small">{t(`goals.insufficient.${r.reason}`, r as Record<string, unknown>)}</p>
            ))}
            {weak.source === 'mistakes' && weak.items.length > 0 && <p className="muted small">{t('improve.fromMistakes')}</p>}
            {weak.items.length === 0 ? (
              <p>{t('improve.noWeakness')}</p>
            ) : (
              <ol className="weaknesses">
                {weak.items.map((w, i) => <WeaknessItem key={`${w.metric}-${w.phase}`} w={w} rank={i + 1} lessons={recs} />)}
              </ol>
            )}
          </section>
        )}
        <div>
          <section>
            <h3>{t('improve.reviewTitle')}</h3>
            <p>{t('review.counts', { due: review.due_count, total: review.total })}</p>
            {review.due_count > 0 && <a className="button" href="#/review">{t('improve.startReview')}</a>}
          </section>
          {data.mindset && <MindsetSection profile={data.mindset} />}
        </div>
      </div>
      <RepertoireSection weak={data.repertoire_weak} summary={data.repertoire} lessons={lessons} onChanged={load} />
    </div>
  )
}
