import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { TipsParams } from '../api/types'
import { errorText } from '../lib/errors'
import { TIP_SECTIONS } from './sections'

/** Bỏ dấu tiếng Việt để tìm "do linh hoat" vẫn ra "Độ linh hoạt". */
export function fold(text: string): string {
  return text
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'D')
    .toLowerCase()
}

export function TipsPage() {
  const { t } = useTranslation()
  const [params, setParams] = useState<TipsParams | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState('')

  useEffect(() => {
    api.tipsParams().then(setParams, (e: unknown) => setError(errorText(t, e)))
  }, [t])

  const sections = useMemo(() => {
    if (!params) return []
    const q = fold(query.trim())
    return TIP_SECTIONS.map((s) => ({
      id: s.id,
      title: t(`tips.sections.${s.id}`),
      terms: s.terms
        .map((id) => ({ id, name: t(`tips.terms.${id}.name`), desc: t(`tips.terms.${id}.desc`, params) }))
        .filter((term) => !q || fold(`${term.name} ${term.desc}`).includes(q)),
    })).filter((s) => s.terms.length > 0)
  }, [params, query, t])

  return (
    <div className="tips">
      <h2>{t('tips.title')}</h2>
      <p className="muted">{t('tips.intro')}</p>
      {error && <p className="error">{error}</p>}
      {!params && !error && <p>{t('common.loading')}</p>}
      {params && (
        <>
          <input
            type="search"
            className="tips-search"
            placeholder={t('tips.search')}
            aria-label={t('tips.search')}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          {!query && (
            <nav className="tips-toc">
              {sections.map((s) => (
                <button
                  key={s.id}
                  className="link"
                  onClick={() => document.getElementById(`tips-${s.id}`)?.scrollIntoView({ behavior: 'smooth' })}
                >
                  {s.title}
                </button>
              ))}
            </nav>
          )}
          {sections.length === 0 && <p className="muted">{t('tips.noMatch')}</p>}
          {sections.map((s) => (
            <section key={s.id} id={`tips-${s.id}`}>
              <h3>{s.title}</h3>
              <dl>
                {s.terms.map((term) => (
                  <div key={term.id} className="tip">
                    <dt>{term.name}</dt>
                    <dd>{term.desc}</dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
        </>
      )}
    </div>
  )
}
