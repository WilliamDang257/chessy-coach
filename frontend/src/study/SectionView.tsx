import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { StudySection } from '../api/types'
import { StudyBoard } from './StudyBoard'
import { local } from './text'

/** Một phần bài giảng: biến chính xem từng nước, các nhánh "nếu đi khác thì sao" và mục bên lề có dẫn nguồn. */
export function SectionView({ section }: { section: StudySection }) {
  const { t, i18n } = useTranslation()
  const [branch, setBranch] = useState<number | null>(null) // null: biến chính
  const [index, setIndex] = useState(0) // số nước đã đi trên bàn minh họa
  const steps = branch === null ? section.steps : section.branches[branch].steps
  const step = index > 0 ? steps[index - 1] : null
  const fen = step?.fen ?? section.fen

  const open = (next: number | null, at: number) => {
    setBranch(next)
    setIndex(at)
  }
  const stepper = (
    <>
      <p className="study-moves">
        {steps.map((s, i) => (
          <button key={i} className="sm ghost" aria-pressed={index === i + 1} onClick={() => setIndex(i + 1)}>
            {s.san}
          </button>
        ))}
      </p>
      <div className="study-actions">
        <button className="sm" disabled={index === 0} onClick={() => setIndex(0)}>{t('study.stepStart')}</button>
        <button className="sm" disabled={index === 0} onClick={() => setIndex(index - 1)}>{t('study.stepBack')}</button>
        <button className="sm" disabled={index === steps.length} onClick={() => setIndex(index + 1)}>
          {t('study.stepNext')}
        </button>
      </div>
      {/* Mọi ghi chú xếp chồng một ô, chỉ hiện ghi chú của nước đang xem: chiều cao cố định, không đẩy phần dưới. */}
      {steps.some((s) => s.note) && (
        <div className="study-notes" role="status">
          {steps.map((s, i) => s.note && (
            <p key={i} className="notice" hidden={index !== i + 1}>{local(s.note, i18n.language)}</p>
          ))}
        </div>
      )}
    </>
  )

  return (
    <div className="review">
      {fen && <StudyBoard fen={fen} orientation={section.orientation} lastMove={step?.uci ?? null} />}
      <div className="side-col">
        <h3>{local(section.title, i18n.language)}</h3>
        <p>{local(section.body, i18n.language)}</p>
        {branch === null && section.steps.length > 0 && stepper}
        {section.branches.length > 0 && (
          <>
            <h4>{t(section.steps.length > 0 ? 'study.branches' : 'study.branchesOnly')}</h4>
            <ul className="study-branches">
              {section.branches.map((b, i) => (
                <li key={i}>
                  <button aria-expanded={branch === i} onClick={() => (branch === i ? open(null, 0) : open(i, 1))}>
                    <b>{b.moves.join(', ')}</b>
                    {b.outcome && <span className="pill">{t(`study.outcome.${b.outcome}`)}</span>}
                  </button>
                  {branch === i && (
                    <div className="study-branch">
                      <p>{local(b.body, i18n.language)}</p>
                      {stepper}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </>
        )}
        {section.asides.map((a, i) => (
          <aside key={i} className="study-aside">
            <p className="study-aside-title">
              <span className="pill">{t(`study.aside.${a.kind}`)}</span> <b>{local(a.title, i18n.language)}</b>
            </p>
            <p>{local(a.body, i18n.language)}</p>
            <p className="muted small">
              {t('study.asideSource')}{' '}
              {a.sources.map((s, n) => (
                <span key={s.url}>
                  {n > 0 && '; '}
                  <a href={s.url} target="_blank" rel="noreferrer">{s.title}</a>
                </span>
              ))}
            </p>
          </aside>
        ))}
      </div>
    </div>
  )
}
