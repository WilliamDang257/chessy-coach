import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { ExplainDepth, Explanation, Fact } from '../api/types'
import { errorText } from '../lib/errors'
import { renderFact } from '../lib/explain'

const FACT_LAYERS = ['direct', 'direct_best', 'tactical', 'positional', 'positional_best'] as const
const DEPTHS: ExplainDepth[] = ['short', 'medium', 'deep']

/**
 * Giải thích nhiều tầng ở chế độ không dùng LLM: sự kiện từ ``explain_move`` hiển thị thành thẻ theo tầng
 * với câu mẫu. Tầng không có sự kiện thì bỏ qua (coach-rules: không lấp chỗ trống bằng lời chung chung).
 */
export function ExplainPanel({ gameId, ply }: { gameId: number; ply: number }) {
  const { t } = useTranslation()
  const [depth, setDepth] = useState<ExplainDepth>('medium')
  const [result, setResult] = useState<{ key: string; data?: Explanation; error?: string } | null>(null)
  const key = `${gameId}:${ply}:${depth}`

  useEffect(() => {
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
  const layers = data
    ? FACT_LAYERS.map((name) => {
        const facts = (data.layers[name] ?? []) as Fact[]
        const lines = facts.map((f) => renderFact(t, f, data.is_user_move)).filter((s): s is string => !!s)
        return { name, lines }
      }).filter((l) => l.lines.length > 0)
    : []

  return (
    <section className="explain" aria-label={t('explain.title')}>
      <div className="explain-head">
        <h3>{t('explain.title')}</h3>
        <div role="group" aria-label={t('explain.title')}>
          {DEPTHS.map((d) => (
            <button key={d} className={d === depth ? 'active' : ''} aria-pressed={d === depth} onClick={() => setDepth(d)}>
              {t(`explain.depth.${d}`)}
            </button>
          ))}
        </div>
      </div>
      {!current && <p className="muted">{t('common.loading')}</p>}
      {current?.error && <p className="error">{current.error}</p>}
      {data && !data.analyzed && <p className="muted">{t('explain.notAnalyzed')}</p>}
      {data && layers.length === 0 && <p className="muted">{t('explain.noFacts')}</p>}
      {layers.map((l) => (
        <div key={l.name} className="layer">
          <h4>{t(`explain.layer.${l.name}`)}</h4>
          <ul>
            {l.lines.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  )
}
