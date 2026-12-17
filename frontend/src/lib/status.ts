import type { TFunction } from 'i18next'
import type { GameSummary } from '../api/types'

/** Trạng thái phân tích của ván; đang chạy thì kèm tiến độ (ví dụ "Đang phân tích 30/64 thế cờ"). */
export function analysisStatusText(t: TFunction, g: GameSummary): string {
  const p = g.analysis_progress
  if (g.analysis_status === 'running' && p) {
    return t(`status.progress.${p.stage}`, { done: p.done, total: p.total })
  }
  return t(`status.${g.analysis_status}`)
}
