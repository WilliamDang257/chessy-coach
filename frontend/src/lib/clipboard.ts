/** Chép văn bản vào clipboard; trả false nếu WebView/trình duyệt từ chối (UI khi đó hiện văn bản để chép tay). */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}

export function appLanguage(language: string | undefined): 'vi' | 'en' {
  return language?.startsWith('en') ? 'en' : 'vi'
}
