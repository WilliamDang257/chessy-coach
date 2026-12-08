import type { TFunction } from 'i18next'
import { ApiError } from '../api/client'

/** Thông báo lỗi đã dịch: ưu tiên mã lỗi có trong i18n, nếu không dùng message của backend. */
export function errorText(t: TFunction, e: unknown): string {
  if (e instanceof ApiError) {
    const key = `errors.${e.code}`
    const translated = t(key)
    return translated !== key ? translated : t('common.error', { message: e.message })
  }
  return t('common.error', { message: e instanceof Error ? e.message : String(e) })
}
