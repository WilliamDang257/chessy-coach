import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { TipsParams } from '../api/types'
import { errorText } from '../lib/errors'
import { Icon } from '../lib/icons'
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

/** Sổ tay: chọn nhóm ở cột trái hoặc tìm trong tất cả; mỗi mục là một thẻ ngắn. */
export function TipsPage() {
  const { t } = useTranslation()
  const [params, setParams] = useState<TipsParams | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [picked, setPicked] = useState<string | null>(null)

  useEffect(() => {
    api.tipsParams().then(setParams, (e: unknown) => setError(errorText(t, e)))
  }, [t])

  const sections = useMemo(() => {
    if (!params) return []
    const q = fold(query.trim())
    return TIP_SECTIONS.map((s) => ({
      ...s,
      title: t(`tips.sections.${s.id}`),
      items: s.terms
        .map((id) => ({ id, name: t(`tips.terms.${id}.name`), desc: t(`tips.terms.${id}.desc`, params) }))
        .filter((term) => !q || fold(`${term.name} ${term.desc}`).includes(q)),
    }))
  }, [params, query, t])

  const searching = query.trim() !== ''
  const total = sections.reduce((n, s) => n + s.items.length, 0)
  // Đang tìm thì tìm trong mọi nhóm; không tìm thì chỉ hiện nhóm đang chọn (hoặc tất cả).
  const shown = sections.filter((s) => s.items.length > 0 && (searching || picked === null || picked === s.id))

  return (
    <div className="tips">
      <header className="page-head">
        <h2>{t('tips.title')}</h2>
        <p className="muted">{t('tips.intro')}</p>
      </header>
      {error && <p className="error">{error}</p>}
      {!params && !error && <p className="muted">{t('common.loading')}</p>}
      {params && (
        <div className="tips-layout">
          <aside>
            <input
              type="search"
              placeholder={t('tips.search')}
              aria-label={t('tips.search')}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <nav aria-label={t('tips.toc')}>
              <button aria-pressed={!searching && picked === null} onClick={() => { setPicked(null); setQuery('') }}>
                <span>{t('tips.all')}</span>
                <span className="num">{total}</span>
              </button>
              {sections.map((s) => (
                <button
                  key={s.id}
                  aria-pressed={!searching && picked === s.id}
                  disabled={s.items.length === 0}
                  onClick={() => { setPicked(s.id); setQuery('') }}
                >
                  <Icon name={s.icon} size={16} />
                  <span>{s.title}</span>
                  <span className="num">{s.items.length}</span>
                </button>
              ))}
            </nav>
          </aside>
          <div>
            {searching && total > 0 && <p className="muted small" role="status">{t('tips.found', { count: total })}</p>}
            {shown.length === 0 && (
              <div className="empty">
                <p>{t('tips.noMatch')}</p>
                <button onClick={() => setQuery('')}>{t('tips.clear')}</button>
              </div>
            )}
            {shown.map((s) => (
              <section key={s.id}>
                <div className="section-head">
                  <h3>{s.title}</h3>
                  {s.page && <a className="small" href={`#/${s.page}`}>{t('tips.open')}: {t(`nav.${s.page}`)}</a>}
                </div>
                <dl className="tip-grid">
                  {s.items.map((term) => (
                    <div key={term.id} className="tip">
                      <dt>{term.name}</dt>
                      <dd>{term.desc}</dd>
                    </div>
                  ))}
                </dl>
              </section>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
