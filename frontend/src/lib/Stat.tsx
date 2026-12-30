import type { ReactNode } from 'react'

/** Ô số liệu ở đầu trang; đặt trong `<div className="stats">`. */
export function Stat({ value, label, tone }: { value: ReactNode; label: string; tone?: 'accent' }) {
  return (
    <div className={tone ? `stat stat-${tone}` : 'stat'}>
      <strong>{value}</strong>
      <span>{label}</span>
    </div>
  )
}
