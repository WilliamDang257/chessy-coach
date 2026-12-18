import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { ExplainDepth, ExplainLine, Explanation, Fact } from '../api/types'
import { errorText } from '../lib/errors'
import { lineText, planText, renderFact } from '../lib/explain'

const DEPTHS: ExplainDepth[] = ['short', 'medium', 'deep']
// Sự kiện trực tiếp/thế cờ đáng đưa lên câu tóm tắt của một nước sai, theo thứ tự ưu tiên.
const KEY_FACTS = ['moves_into_attack', 'leaves_hanging', 'capture', 'unstoppable_pawn_lost', 'king_shield_weakened']

function puzzleHref(themes: string[]): string {
  return themes.length ? `#/puzzles?themes=${themes.join(',')}` : '#/puzzles'
}

function asFact(line: ExplainLine): Fact {
  return { type: 'line', ...line }
}

/** Mục 1: một câu quan trọng nhất, ghép từ dữ liệu đã có (không viết lời chung chung). */
function summary(t: TFunction, data: Explanation, isUser: boolean): string | null {
  const variant = data.presentation.variant
  if (variant === 'theory') {
    return data.opening ? t('explain.summary.theory', { name: data.opening.name, eco: data.opening.eco }) : null
  }
  if (variant === 'good') return t('explain.summary.good', { move: data.move.san })
  if (variant === 'mistake' || variant === 'missed_tactic') {
    const facts = [...(data.layers.direct ?? []), ...(data.layers.positional?.deltas ?? [])]
    for (const type of KEY_FACTS) {
      const f = facts.find((x) => x.type === type && (type !== 'capture' || Number(x.see ?? 0) < 0))
      const text = f && renderFact(t, f, isUser)
      if (text) return text
    }
    const tac = data.layers.tactical
    if (variant === 'missed_tactic' && tac?.missed) {
      return t('explain.summary.missed', { line: lineText(t, asFact(tac.missed)) })
    }
    if (tac?.refutation) return t('explain.summary.refuted', { line: lineText(t, asFact(tac.refutation)) })
  }
  return null
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="layer">
      <h4>{title}</h4>
      {children}
    </div>
  )
}

function List({ items }: { items: string[] }) {
  return (
    <ul>
      {items.map((l, i) => (
        <li key={i}>{l}</li>
      ))}
    </ul>
  )
}

/**
 * Giải thích một nước theo mẫu move_explanation_v1 (coach-rules mục 4.1), không dùng LLM: dữ liệu từ
 * ``explain_move``, mục hiển thị theo ``presentation.sections`` (backend đã bỏ mục không có dữ liệu).
 */
export function ExplainPanel({
  gameId,
  ply,
  userIsWhite,
  onRetry,
}: {
  gameId: number
  ply: number
  userIsWhite: boolean
  onRetry?: (ply: number) => void
}) {
  const { t } = useTranslation()
  const [chosen, setChosen] = useState<ExplainDepth | null>(null)
  const [prefDepth, setPrefDepth] = useState<ExplainDepth | null>(null)
  const [result, setResult] = useState<{ key: string; data?: Explanation; error?: string } | null>(null)
  const [revealed, setRevealed] = useState<string | null>(null)
  const depth = chosen ?? prefDepth
  const key = `${gameId}:${ply}:${depth}`

  // Độ sâu mặc định theo cài đặt Huấn luyện (coach_prefs.explain_depth).
  useEffect(() => {
    let cancelled = false
    api.settings().then(
      (s) => !cancelled && setPrefDepth(s.coach_prefs?.explain_depth ?? 'medium'),
      () => !cancelled && setPrefDepth('medium'),
    )
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    if (!depth) return
    let cancelled = false
    api.explain(gameId, ply, depth).then(
      (data) => !cancelled && setResult({ key, data }),
      (e: unknown) => !cancelled && setResult({ key, error: errorText(t, e) }),
    )
    return () => {
      cancelled = true
    }
  }, [gameId, ply, depth, key, t])

  const current = result?.key === key ? result : null
  const data = current?.data
  const isUser = data?.by === 'user'
  const shown = new Set(data?.presentation.sections ?? [])
  const facts = (list: Fact[] | undefined, mine: boolean) =>
    (list ?? []).map((f) => renderFact(t, f, mine)).filter((s): s is string => !!s)

  let body: ReactNode = null
  if (data) {
    const tac = data.layers.tactical
    const sum = shown.has(1) ? summary(t, data, isUser) : null
    const plan = (data.layers.plan ?? []).map((p) => planText(t, p, userIsWhite)).filter((s): s is string => !!s)
    const training = data.training
    const mindset = data.mindset
    body = (
      <>
        {!data.analyzed && <p className="muted">{t('explain.notAnalyzed')}</p>}
        {shown.has(0) && (
          <p className="explain-title">
            <strong>
              {data.move.number} {data.move.san}
            </strong>
            {data.class && <span className={`badge ${data.class}`}> {t(`class.${data.class}`)}</span>}
            <span className="muted">
              {' · '}
              {t(isUser ? 'explain.byUser' : 'explain.byOpponent')} · {t(`game.phase.${data.phase}`)}
              {data.wp_before != null && data.wp_after != null && (
                <> · {t('explain.wp', { before: data.wp_before, after: data.wp_after })}</>
              )}
            </span>
          </p>
        )}
        {sum && <p className="explain-summary">{sum}</p>}
        {shown.has(2) && (
          <Section title={t('explain.section.direct')}>
            <List items={facts(data.layers.direct, isUser)} />
          </Section>
        )}
        {shown.has(3) && tac && (
          <Section title={t(`explain.section.${data.presentation.variant === 'missed_tactic' ? 'missed' : 'tactical'}`)}>
            <List
              items={(['refutation', 'missed', 'proof'] as const).flatMap((k) => {
                const line = tac[k]
                const name = k === 'refutation' && !isUser ? 'refutationReply' : k
                return line ? [t(`explain.line.${name}`, { line: lineText(t, asFact(line)) })] : []
              })}
            />
          </Section>
        )}
        {shown.has(4) && data.best_lines && (
          <Section title={t(isUser ? 'explain.section.best' : 'explain.section.bestReply')}>
            <ol>
              {data.best_lines.map((l, i) => (
                <li key={i}>
                  {l.san.join(' ')}
                  {l.wp != null && <span className="muted"> — {t('explain.wpOne', { wp: l.wp })}</span>}
                </li>
              ))}
            </ol>
          </Section>
        )}
        {shown.has(5) && data.layers.comparison && (
          <Section title={t('explain.section.comparison')}>
            <List items={facts([...data.layers.comparison.best_direct, ...data.layers.comparison.best_positional], true)} />
          </Section>
        )}
        {shown.has(6) && (
          <Section title={t('explain.section.positional')}>
            <List items={facts(data.layers.positional?.deltas, isUser)} />
          </Section>
        )}
        {shown.has(7) && plan.length > 0 && (
          <Section title={t('explain.section.plan')}>
            <List items={plan} />
          </Section>
        )}
        {shown.has(8) && (
          <Section title={t('explain.section.principle')}>
            <ul>
              {(data.layers.principle ?? []).map((p) => (
                <li key={p.id}>
                  {t(`explain.principle.${p.id}`)}
                  {p.puzzle_themes?.length ? (
                    <>
                      {' '}
                      <a href={puzzleHref(p.puzzle_themes)}>{t('explain.practice')}</a>
                    </>
                  ) : null}
                </li>
              ))}
            </ul>
          </Section>
        )}
        {shown.has(9) && mindset && (
          <Section title={t(isUser ? 'explain.section.mindset' : 'explain.section.askNow')}>
            {isUser && mindset.phrasing && revealed !== key ? (
              <p>
                {t('explain.askFirst')}{' '}
                <button onClick={() => setRevealed(key)}>{t('explain.showDiagnosis')}</button>
              </p>
            ) : (
              <ul>
                {mindset.phrasing && (
                  <li>
                    {mindset.phrasing}
                    {mindset.confidence === 'low' && <span className="muted"> {t('mindset.unsure')}</span>}
                  </li>
                )}
                {mindset.question && <li>{t('explain.question', { text: mindset.question })}</li>}
                {mindset.habit && <li>{t('explain.habit', { text: mindset.habit })}</li>}
              </ul>
            )}
          </Section>
        )}
        {shown.has(10) && training && (
          <Section title={t('explain.section.training')}>
            <p className="explain-actions">
              {training.retry_ply != null && onRetry && (
                <button onClick={() => onRetry(training.retry_ply as number)}>{t('retry.button')}</button>
              )}
              {training.puzzle_themes.length > 0 && (
                <a href={puzzleHref(training.puzzle_themes)}>
                  {t('explain.puzzles', { themes: training.puzzle_themes.map((m) => t(`motif.${m}`, m)).join(', ') })}
                </a>
              )}
            </p>
          </Section>
        )}
        {shown.has(11) && data.source && (
          <p className="muted small">
            {t(data.source.lines_depth ? 'explain.sourceLines' : 'explain.source', {
              engine: data.source.engine,
              depth: data.source.depth,
              lines: data.source.lines_depth,
            })}
          </p>
        )}
      </>
    )
  }

  return (
    <section className="explain" aria-label={t('explain.title')}>
      <div className="explain-head">
        <h3>{t('explain.title')}</h3>
        <div role="group" aria-label={t('explain.title')}>
          {DEPTHS.map((d) => (
            <button key={d} className={d === depth ? 'active' : ''} aria-pressed={d === depth} onClick={() => setChosen(d)}>
              {t(`explain.depth.${d}`)}
            </button>
          ))}
        </div>
      </div>
      {!current && <p className="muted">{t('common.loading')}</p>}
      {current?.error && <p className="error">{current.error}</p>}
      {body}
    </section>
  )
}
