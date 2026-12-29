import type { TFunction } from 'i18next'
import type { LocalText, StudyReason } from '../api/types'
import { metricLabel } from '../goals/GoalsPage'
import { formatMetric } from '../lib/metrics'

/** Nội dung bài học có sẵn hai ngôn ngữ; chọn theo ngôn ngữ giao diện. */
export function local(text: LocalText, language: string): string {
  return language.startsWith('vi') ? text.vi : text.en
}

/** Câu nêu lý do gợi ý, dùng đúng số liệu backend trả về. */
export function reasonText(t: TFunction, r: StudyReason): string {
  switch (r.kind) {
    case 'opening_result':
      return t('study.reason.opening_result', {
        family: r.family,
        color: t(`study.color.${String(r.color)}`),
        pct: Math.round(Number(r.score) * 100),
        games: r.games,
      })
    case 'metric': {
      const metric = String(r.metric)
      return t('study.reason.metric', {
        name: metricLabel(t, { metric, phase: String(r.phase) }),
        value: formatMetric(metric, Number(r.value)),
        median: formatMetric(metric, Number(r.median)),
        band: r.band,
      })
    }
    case 'endgame_kind':
      return t('study.reason.endgame_kind', { ...r, topic: t(`study.topic.${String(r.endgame)}_endgame`) })
    default:
      return t(`study.reason.${r.kind}`, { ...r })
  }
}
