import { Fragment, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { ExplainDepth, ExplainLine, Explanation, Fact } from '../api/types'
import { errorText } from '../lib/errors'
import { asFact, explainSummary as summary, lineMotifNames, planText, renderFact } from '../lib/explain'

/** Thế xuất phát của một biến: trước nước đang giải thích (nước nên đi) hoặc sau nó (cách đối thủ trừng phạt). */
export type LineFrom = 'before' | 'after'
/** Một nước được bấm trong biến: xem `san[0..index]` từ thế `from` trên bàn cờ. */
export type LinePick = { id: string; from: LineFrom; san: string[]; index: number }

const DEPTHS: ExplainDepth[] = ['short', 'medium', 'deep']
function puzzleHref(themes: string[]): string {
  return themes.length ? `#/puzzles?themes=${themes.join(',')}` : '#/puzzles'
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="layer">
      <h4>{title}</h4>
      {children}
    </div>
  )
}

/** Biến dạng các nút ký hiệu nước; bấm để xem thế cờ sau nước đó trên bàn. */
export function MoveLine({
  id,
  from,
  line,
  picked,
  onPick,
}: {
  id: string
  from: LineFrom
  line: Pick<ExplainLine, 'san' | 'motifs'>
  picked?: { id: string; index: number } | null
  onPick?: (p: LinePick) => void
}) {
  const { t } = useTranslation()
  const names = lineMotifNames(t, asFact(line))
  return (
    <span className="san-line">
      {line.san.map((m, i) => (
        <Fragment key={i}>
          {i > 0 && ' '}
          {onPick ? (
            <button
              type="button"
              className={`san ${picked?.id === id && picked.index === i ? 'active' : ''}`}
              aria-pressed={picked?.id === id && picked.index === i}
              title={t('explain.showOnBoard')}
              onClick={() => onPick({ id, from, san: line.san, index: i })}
            >
              {m}
            </button>
          ) : (
            <span className="san">{m}</span>
          )}
        </Fragment>
      ))}
      {names.length > 0 && ` (${names.join(', ')})`}
    </span>
  )
}

// Mã chỗ cho một biến trong câu dịch, thay bằng <MoveLine> khi hiển thị.
const slot = (id: string) => `\uE000${id}\uE000`
function withLines(text: string, lines: Record<string, ReactNode>): ReactNode {
  return text.split(/\uE000([^\uE000]+)\uE000/).map((part, i) => (i % 2 ? <Fragment key={i}>{lines[part]}</Fragment> : part))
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
  picked,
  onPickMove,
}: {
  gameId: number
  ply: number
  userIsWhite: boolean
  onRetry?: (ply: number) => void
  /** Nước đang xem trên bàn (để tô đậm). */
  picked?: { id: string; index: number } | null
  onPickMove?: (p: LinePick) => void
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
    const bestFrom: LineFrom = data.presentation.variant === 'opponent' ? 'after' : 'before'
    const moves = (id: string, from: LineFrom, line: ExplainLine) => (
      <MoveLine id={id} from={from} line={line} picked={picked} onPick={onPickMove} />
    )
    const tacFrom = (k: 'refutation' | 'missed' | 'proof'): LineFrom => (k === 'refutation' ? 'after' : 'before')
    const sumText = shown.has(1) ? summary(t, data, isUser, (_l, kind) => slot(kind)) : null
    const sum =
      sumText &&
      withLines(sumText, {
        missed: tac?.missed && moves('missed', 'before', tac.missed),
        refutation: tac?.refutation && moves('refutation', 'after', tac.refutation),
      })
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
            <ul>
              {(['refutation', 'missed', 'proof'] as const).map((k) => {
                const line = tac[k]
                const name = k === 'refutation' && !isUser ? 'refutationReply' : k
                return line ? <li key={k}>{withLines(t(`explain.line.${name}`, { line: slot(k) }), { [k]: moves(k, tacFrom(k), line) })}</li> : null
              })}
            </ul>
          </Section>
        )}
        {shown.has(4) && data.best_lines && (
          <Section title={t(isUser ? 'explain.section.best' : 'explain.section.bestReply')}>
            <ol>
              {data.best_lines.map((l, i) => (
                <li key={i}>
                  {moves(`best-${i}`, bestFrom, l)}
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
        <div className="segmented" role="group" aria-label={t('explain.title')}>
          {DEPTHS.map((d) => (
            <button key={d} aria-pressed={d === depth} onClick={() => setChosen(d)}>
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
