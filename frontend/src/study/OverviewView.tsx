import { useTranslation } from 'react-i18next'
import type { LocalText, StudyOverview } from '../api/types'
import { StudyBoard } from './StudyBoard'
import { local } from './text'

/** Đọc trước bài giảng: bức tranh chung, mục tiêu hai bên, điểm mạnh/yếu (khai cuộc) và nguyên tắc cần nhớ. */
export function OverviewView({ overview }: { overview: StudyOverview }) {
  const { t, i18n } = useTranslation()
  const list = (items: LocalText[]) => (
    <ul>{items.map((x) => <li key={x.en}>{local(x, i18n.language)}</li>)}</ul>
  )
  return (
    <div className="review">
      {overview.fen && <StudyBoard fen={overview.fen} orientation={overview.orientation} lastMove={null} />}
      <div className="side-col study-overview">
        <p>{local(overview.about, i18n.language)}</p>
        <h3>{t('study.overview.goals')}</h3>
        <ul>
          <li><b>{t('study.overview.white')}</b> {local(overview.white, i18n.language)}</li>
          <li><b>{t('study.overview.black')}</b> {local(overview.black, i18n.language)}</li>
        </ul>
        {overview.strengths.length > 0 && (
          <div className="study-pros">
            <div><h3>{t('study.overview.strengths')}</h3>{list(overview.strengths)}</div>
            <div><h3>{t('study.overview.weaknesses')}</h3>{list(overview.weaknesses)}</div>
          </div>
        )}
        <div className="study-aside">
          <h3>{t('study.overview.principles')}</h3>
          {list(overview.principles)}
        </div>
      </div>
    </div>
  )
}
