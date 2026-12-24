/** Hàm của bản desktop (pywebview `js_api`, xem backend/desktop.py). Trong trình duyệt thường không có. */
interface DesktopApi {
  open_claude?: () => Promise<boolean>
}

declare global {
  interface Window {
    pywebview?: { api?: DesktopApi }
  }
}

export const CLAUDE_URL = 'https://claude.ai/new'

/**
 * Mở claude.ai để hỏi đáp ván: bản desktop mở cửa sổ riêng cạnh bàn cờ (giữ đăng nhập giữa các lần mở),
 * trình duyệt thì mở tab mới. Trả về nơi đã mở.
 */
export async function openClaude(): Promise<'window' | 'browser'> {
  const open = window.pywebview?.api?.open_claude
  if (open) {
    try {
      if (await open()) return 'window'
    } catch {
      // rơi xuống mở bằng trình duyệt
    }
  }
  window.open(CLAUDE_URL, '_blank', 'noopener')
  return 'browser'
}
