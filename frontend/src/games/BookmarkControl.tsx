import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { GameBookmark } from '../api/types'
import { errorText } from '../lib/errors'
import { Icon } from '../lib/icons'

/** Nút ngôi sao bật/tắt dấu “xem lại sau” của một ván (dùng ở danh sách ván). */
export function BookmarkStar({
  gameId,
  bookmark,
  onChange,
}: {
  gameId: number
  bookmark: GameBookmark | null | undefined
  onChange: (b: GameBookmark | null) => void
}) {
  const { t } = useTranslation()
  const on = !!bookmark
  const toggle = async () => {
    try {
      if (on) {
        await api.deleteBookmark(gameId)
        onChange(null)
      } else {
        onChange(await api.saveBookmark(gameId))
      }
    } catch {
      // giữ nguyên trạng thái; lần làm mới sau sẽ đồng bộ lại
    }
  }
  const label = on ? t('bookmark.remove') : t('bookmark.add')
  return (
    <button
      type="button"
      className={`ghost icon-only bookmark-star${on ? ' on' : ''}`}
      aria-pressed={on}
      aria-label={label}
      title={bookmark?.note ? `${label}: ${bookmark.note}` : label}
      onClick={(e) => {
        e.stopPropagation()
        void toggle()
      }}
    >
      <Icon name="star" size={16} />
    </button>
  )
}

/** Dấu “xem lại sau” ở trang ván: nút bật/tắt và ghi chú ngắn (vì sao cần xem lại). */
export function BookmarkControl({
  gameId,
  bookmark,
  onChange,
}: {
  gameId: number
  bookmark: GameBookmark | null | undefined
  onChange: (b: GameBookmark | null) => void
}) {
  const { t } = useTranslation()
  const [note, setNote] = useState(bookmark?.note ?? '')
  const [error, setError] = useState<string | null>(null)
  // Ghi chú đã lưu đổi (lưu xong, hoặc bỏ dấu): cập nhật ô nhập theo, ngay trong lúc render.
  const [savedNote, setSavedNote] = useState(bookmark?.note ?? '')
  if ((bookmark?.note ?? '') !== savedNote) {
    setSavedNote(bookmark?.note ?? '')
    setNote(bookmark?.note ?? '')
  }
  const on = !!bookmark

  const run = async (action: () => Promise<GameBookmark | null>) => {
    try {
      setError(null)
      onChange(await action())
    } catch (e) {
      setError(errorText(t, e))
    }
  }
  const toggle = () =>
    run(async () => (on ? (await api.deleteBookmark(gameId), null) : api.saveBookmark(gameId, note)))
  const saveNote = () => {
    if (bookmark && note.trim() !== bookmark.note) void run(() => api.saveBookmark(gameId, note))
  }

  return (
    <div className="bookmark-control">
      <button
        type="button"
        className={`toggle bookmark-star${on ? ' on' : ''}`}
        aria-pressed={on}
        onClick={() => void toggle()}
      >
        <Icon name="star" size={16} /> {on ? t('bookmark.marked') : t('bookmark.add')}
      </button>
      {on && (
        <input
          type="text"
          value={note}
          placeholder={t('bookmark.notePlaceholder')}
          aria-label={t('bookmark.noteLabel')}
          maxLength={1000}
          onChange={(e) => setNote(e.target.value)}
          onBlur={saveNote}
          onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
        />
      )}
      {error && <span className="error small">{error}</span>}
    </div>
  )
}
