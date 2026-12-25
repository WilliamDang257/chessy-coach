import { useSyncExternalStore } from 'react'
import { api } from '../api/client'
import type { UiPrefs } from '../api/types'

/** Tùy chọn bố cục, lưu trong cài đặt ở backend: bản desktop chạy cổng ngẫu nhiên mỗi lần mở nên
 *  localStorage (theo origin) không giữ được. */
export const MIN_BOARD_SCALE = 0.5
export const DEFAULT_UI_PREFS: UiPrefs = { sidebar_collapsed: false, board_scale: 1 }

let current: UiPrefs = DEFAULT_UI_PREFS
const listeners = new Set<() => void>()

export function clampBoardScale(value: number): number {
  return Math.round(Math.min(1, Math.max(MIN_BOARD_SCALE, value)) * 100) / 100
}

/** Áp giá trị từ backend (hoặc mặc định khi thiếu). */
export function applyUiPrefs(prefs?: Partial<UiPrefs>): void {
  current = { ...current, ...prefs }
  listeners.forEach((notify) => notify())
}

/** Đổi ngay trên màn hình rồi lưu; lưu lỗi thì vẫn giữ cho phiên này. */
export function saveUiPrefs(patch: Partial<UiPrefs>): void {
  applyUiPrefs(patch)
  api.saveSettings({ ui_prefs: patch }).catch(() => {})
}

function subscribe(notify: () => void): () => void {
  listeners.add(notify)
  return () => listeners.delete(notify)
}

export function useUiPrefs(): UiPrefs {
  return useSyncExternalStore(subscribe, () => current)
}
