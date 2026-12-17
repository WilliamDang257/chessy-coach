// Định dạng giá trị chỉ số theo đơn vị (docs/technical-design.md, "Danh mục chỉ số").
const PERCENT_RATE = new Set(['missed_tactic_rate', 'conversion_rate', 'timeout_loss_rate', 'low_time_blunder_rate'])

export function formatMetric(metric: string, value: number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  if (PERCENT_RATE.has(metric)) return `${Math.round(value * 100)}%`
  if (metric === 'wp_end_of_opening') return `${Math.round(value)}%`
  if (metric === 'blunders_per_game') return value.toFixed(2)
  return value.toFixed(1)
}
