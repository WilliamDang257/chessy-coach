import { useTranslation } from 'react-i18next'
import type { MoveNotesSummary, NoteConfidence, NoteGroup, NoteInsight, NoteIntent } from '../api/types'

const pct = (v: number) => `${Math.round(v * 100)}%`

function practiceHref(themes: string[]): string {
  return themes.length ? `#/puzzles?themes=${themes.join(',')}` : '#/puzzles'
}

/** "12." cho nước trắng, "12..." cho nước đen (ply 1 = 1. trắng). */
function moveLabel(ply: number): string {
  return `${Math.ceil(ply / 2)}${ply % 2 === 1 ? '.' : '...'}`
}

function Insight({ insight }: { insight: NoteInsight }) {
  const { t } = useTranslation()
  const text = t(`profile.notes.insight.${insight.kind}`, {
    rate: pct(insight.value),
    intent: insight.intent ? t(`notes.intent.${insight.intent}`) : '',
    label: insight.label ? t(`mindsetName.${insight.label}`, { defaultValue: insight.label }) : '',
  })
  return (
    <li className="note-insight">
      <p>{text}</p>
      <p className="muted small">{t(`profile.notes.suggest.${insight.kind}`)}</p>
      {insight.puzzle_themes && insight.puzzle_themes.length > 0 && (
        <a className="small" href={practiceHref(insight.puzzle_themes)}>
          {t('profile.notes.practice')} →
        </a>
      )}
    </li>
  )
}

function GroupTable<K extends string>({
  groups,
  keyLabel,
  label,
  share,
}: {
  groups: Partial<Record<K, NoteGroup>>
  keyLabel: string
  label: (k: K) => string
  share?: Partial<Record<K, number>>
}) {
  const { t } = useTranslation()
  const rows = (Object.entries(groups) as [K, NoteGroup][]).sort((a, b) => b[1].n - a[1].n)
  return (
    <table className="compact">
      <thead>
        <tr>
          <th>{keyLabel}</th>
          <th className="num">{t('profile.notes.colN')}</th>
          {share && <th>{t('profile.notes.colShare')}</th>}
          <th className="num">{t('profile.notes.colAccuracy')}</th>
          <th className="num">{t('profile.notes.colErrors')}</th>
          <th className="num">{t('profile.notes.colGood')}</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(([k, g]) => (
          <tr key={k}>
            <td>{label(k)}</td>
            <td className="num">{g.n}</td>
            {share && (
              <td>
                <span className="share-bar" aria-hidden="true">
                  <span style={{ width: pct(share[k] ?? 0) }} />
                </span>{' '}
                <span className="small">{pct(share[k] ?? 0)}</span>
              </td>
            )}
            <td className="num">{g.accuracy.toFixed(1)}</td>
            <td className="num">{pct(g.error_rate)}</td>
            <td className="num">{pct(g.good_rate)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** Tổng hợp ghi chú nước đi: lối chơi theo mục đích, tự tin so với kết quả, nhận xét kèm đề xuất. */
export function NotesSection({ data }: { data: MoveNotesSummary }) {
  const { t } = useTranslation()
  return (
    <section className="card notes-summary">
      <div className="section-head">
        <h3>✎ {t('profile.notes.title')}</h3>
        {data.count > 0 && <span className="muted small">{t('profile.notes.count', { count: data.count })}</span>}
      </div>
      {data.count === 0 ? (
        <p className="muted">{t('profile.notes.empty', { n: data.min_notes })}</p>
      ) : (
        <>
          {data.count < data.min_notes && <p className="muted small">{t('profile.notes.few', { count: data.count, n: data.min_notes })}</p>}
          <div className="profile-grid">
            <div>
              <h4>{t('profile.notes.style')}</h4>
              <p className="small">
                {data.style.dominant
                  ? t('profile.notes.dominant', { intent: t(`notes.intent.${data.style.dominant}`) })
                  : t('profile.notes.balanced')}
              </p>
              <GroupTable<NoteIntent>
                groups={data.by_intent}
                keyLabel={t('profile.notes.colIntent')}
                label={(k) => t(`notes.intent.${k}`)}
                share={data.style.shares}
              />
              <h4>{t('profile.notes.byConfidence')}</h4>
              <GroupTable<NoteConfidence>
                groups={data.by_confidence}
                keyLabel={t('profile.notes.colConfidence')}
                label={(k) => t(`notes.confidence.${k}`)}
              />
            </div>
            <div>
              {data.insights.length > 0 && (
                <>
                  <h4>{t('profile.notes.insights')}</h4>
                  <ul className="note-insights">
                    {data.insights.map((i) => (
                      <Insight key={`${i.kind}-${i.intent ?? ''}-${i.label ?? ''}`} insight={i} />
                    ))}
                  </ul>
                </>
              )}
              {data.recent.length > 0 && (
                <>
                  <h4>{t('profile.notes.recent')}</h4>
                  <ul className="note-recent">
                    {data.recent.map((r) => (
                      <li key={`${r.game_id}-${r.ply}`}>
                        <a href={`#/games/${r.game_id}?ply=${r.ply}`}>
                          {t('profile.notes.ply', { game: r.game_id, move: moveLabel(r.ply) })}
                        </a>
                        {r.class && <span className={`q-tag q-${r.class}`}>{t(`class.${r.class}`, { defaultValue: r.class })}</span>}
                        {r.intent && <span className="muted small"> · {t(`notes.intent.${r.intent}`)}</span>}
                        <blockquote>{r.text}</blockquote>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </div>
          </div>
        </>
      )}
    </section>
  )
}
