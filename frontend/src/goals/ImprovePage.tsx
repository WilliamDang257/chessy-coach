import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { ImproveData, MindsetProfile, PlanFocusInput, RepertoireNode, StudyRecommendation, Weakness, WeeklyPlan } from '../api/types'
import { errorText } from '../lib/errors'
import { formatMetric } from '../lib/metrics'
import { local } from '../study/text'
import { metricLabel } from './GoalsPage'

function moveNumber(ply: number): string {
  return `${Math.ceil(ply / 2)}${ply % 2 === 1 ? '.' : '...'}`
}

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

function WeaknessItem({ w, lessons }: { w: Weakness; lessons: StudyRecommendation[] }) {
  const { t, i18n } = useTranslation()
  const lesson = lessonFor(w, lessons)
  return (
    <li className="weakness">
      <strong>{metricLabel(t, w)}</strong>
      {w.value !== undefined && (
        <span>
          {' '}· {t('improve.you')} {formatMetric(w.metric, w.value)}
          {w.band_median !== undefined && <> · {t('improve.band')} {formatMetric(w.metric, w.band_median)}</>}
        </span>
      )}
      {w.count !== undefined && <span> · {t('improve.count', { n: w.count, games: w.sample_games })}</span>}
      {w.focus_topics.length > 0 && (
        <span className="muted"> · {t('improve.motifs')}: {w.focus_topics.map((m) => t(`motif.${m}`, m)).join(', ')}</span>
      )}
      <div className="small">
        <a href={puzzleLink(w.puzzle_themes)}>
          {t('improve.practice')}
          {w.puzzle_themes.length > 0 && ` (${w.puzzle_themes.join(' + ')})`}
        </a>
        {lesson && (
          <span> · <a href={`#/study/${lesson.lesson_id}`}>{t('study.improveLesson', { title: local(lesson.title, i18n.language) })}</a></span>
        )}
        {w.examples.map((e) => (
          <span key={`${e.game_id}-${e.ply}`}>
            {' '}· <a href={`#/games/${e.game_id}?ply=${e.ply}`}>
              {t('improve.example', { move: moveNumber(e.ply), opponent: e.opponent ?? '?', date: e.played_at.slice(0, 10) })}
            </a>
          </span>
        ))}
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
                <span className="muted"> · {f.puzzle_themes.length ? f.puzzle_themes.join(' + ') : t('improve.anyTheme')}</span>
                <div className="progress-row">
                  <span className="gap-bar">
                    <span style={{ width: `${Math.min(100, (f.done_count / Math.max(f.suggested_count, 1)) * 100)}%` }} />
                  </span>
                  {t('improve.done', { done: f.done_count, total: f.suggested_count })}
                  <span className="muted small"> · {t('improve.rating', { group: t(`puzzles.group.${f.rating_group}`), rating: f.puzzle_rating })}</span>
                </div>
                <a className="button" href={puzzleLink(f.puzzle_themes)}>{t('improve.practice')}</a>
              </li>
            ))}
          </ol>
          <button className="link" onClick={() => setEditing(true)}>{t('improve.edit')}</button>{' '}
          <button className="link" onClick={() => void repropose()}>{t('improve.repropose')}</button>
        </>
      )}
      {error && <p className="error">{error}</p>}
    </section>
  )
}

function RepertoireRow({ node, onChanged }: { node: RepertoireNode; onChanged: () => void }) {
  const { t } = useTranslation()
  const set = (status: 'pinned' | 'removed' | null) => {
    api.setRepertoireStatus(node.id, status).then(onChanged, () => {})
  }
  return (
    <li>
      {t('improve.repLine', {
        color: t(`improve.color.${node.color}`),
        move: `${moveNumber(node.ply)}${node.move_san}`,
        times: node.times,
        best: node.best_san ?? '?',
      })}
      {node.user_status === 'pinned' && <span className="muted"> · {t('improve.pinned')}</span>}{' '}
      {node.user_status === 'pinned' ? (
        <button className="link" onClick={() => set(null)}>{t('improve.unpin')}</button>
      ) : (
        <button className="link" onClick={() => set('pinned')}>{t('improve.pin')}</button>
      )}{' '}
      <button className="link" onClick={() => set('removed')}>{t('improve.removeNode')}</button>
    </li>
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
      <ul>
        {enough.map((l) => (
          <li key={l.label}>
            {t('improve.mindsetLine', { pct: Math.round(l.share * 100), name: t(`mindsetName.${l.label}`) })}{' '}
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
  const [lessons, setLessons] = useState<StudyRecommendation[]>([])
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    api.improve().then(setData, (e: unknown) => setError(errorText(t, e)))
  }, [t])
  useEffect(load, [load])
  useEffect(() => {
    api.studyRecommendations().then((r) => setLessons(r.items), () => {}) // mục phụ: lỗi thì không hiện link
  }, [])

  if (error) return <p className="error">{error}</p>
  if (!data) return <p>{t('common.loading')}</p>
  const weak = data.weaknesses
  return (
    <div className="improve">
      <h2>{t('improve.title')}</h2>
      {!data.goal && (
        <p className="notice">
          {t('improve.noGoal')} <a href="#/goals">{t('nav.goals')}</a>
        </p>
      )}
      {!data.puzzles_imported && (
        <p className="notice">
          {t('improve.noPuzzles')} <a href="#/puzzles">{t('nav.puzzles')}</a>
        </p>
      )}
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
            <ol>
              {weak.items.map((w) => <WeaknessItem key={`${w.metric}-${w.phase}`} w={w} lessons={lessons} />)}
            </ol>
          )}
        </section>
      )}
      {data.mindset && <MindsetSection profile={data.mindset} />}
      {data.plan && <PlanSection plan={data.plan} onChange={(plan) => setData({ ...data, plan })} />}
      <section>
        <h3>{t('improve.reviewTitle')}</h3>
        <p>
          {t('review.counts', { due: data.review.due_count, total: data.review.total })}{' '}
          {data.review.due_count > 0 && <a className="button" href="#/review">{t('improve.startReview')}</a>}
        </p>
      </section>
      <section>
        <h3>{t('improve.repTitle')}</h3>
        {data.repertoire_weak.length === 0 ? (
          <p className="muted">{t('improve.repNone')}</p>
        ) : (
          <ul>
            {data.repertoire_weak.map((n) => <RepertoireRow key={n.id} node={n} onChanged={load} />)}
          </ul>
        )}
      </section>
    </div>
  )
}
