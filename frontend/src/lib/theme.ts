/** Giao diện sáng/tối: lựa chọn lưu trong cài đặt (backend), áp bằng data-theme trên <html>.
 *  localStorage chỉ là bộ đệm để trang mở ra đúng màu ngay, trước khi /settings trả về. */
export const THEMES = ['dark', 'light', 'system'] as const
export type ThemePref = (typeof THEMES)[number]
export type ResolvedTheme = 'dark' | 'light'

const KEY = 'ui.theme'
const LIGHT_QUERY = '(prefers-color-scheme: light)'

let current: ThemePref = 'dark'
let unwatch: (() => void) | null = null

export function isThemePref(v: unknown): v is ThemePref {
  return typeof v === 'string' && (THEMES as readonly string[]).includes(v)
}

function systemPrefersLight(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia(LIGHT_QUERY).matches
}

export function resolveTheme(pref: ThemePref): ResolvedTheme {
  if (pref === 'system') return systemPrefersLight() ? 'light' : 'dark'
  return pref
}

function paint(): void {
  document.documentElement.dataset.theme = resolveTheme(current)
}

/** Áp lựa chọn; với "system" thì theo dõi hệ điều hành đổi sáng/tối. */
export function applyTheme(pref: ThemePref): void {
  current = pref
  try {
    window.localStorage.setItem(KEY, pref)
  } catch {
    // localStorage không dùng được (chế độ riêng tư): vẫn áp cho phiên này
  }
  unwatch?.()
  unwatch = null
  if (pref === 'system' && typeof window.matchMedia === 'function') {
    const mq = window.matchMedia(LIGHT_QUERY)
    mq.addEventListener('change', paint)
    unwatch = () => mq.removeEventListener('change', paint)
  }
  paint()
}

/** Gọi trước khi render: dùng lựa chọn đã đệm, mặc định tối. */
export function initTheme(): void {
  let cached: unknown = null
  try {
    cached = window.localStorage.getItem(KEY)
  } catch {
    // bỏ qua
  }
  applyTheme(isThemePref(cached) ? cached : 'dark')
}
