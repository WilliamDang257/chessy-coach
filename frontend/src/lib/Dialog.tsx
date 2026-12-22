import { useEffect, useId, useRef, type HTMLAttributes, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

type DialogProps = {
  title: string
  onClose: () => void
  children: ReactNode
  /** Nút cuối hộp thoại; quy ước: nút phụ trước, nút chính cuối cùng (bên phải). */
  actions?: ReactNode
  narrow?: boolean
} & Omit<HTMLAttributes<HTMLDivElement>, 'title'>

/**
 * Hộp thoại dùng chung: Esc hoặc bấm nền để đóng, focus vào hộp khi mở và trả focus khi đóng.
 * Không tự quản lý trạng thái mở: hiện khi được render.
 */
export function Dialog({ title, onClose, children, actions, narrow, className, ...rest }: DialogProps) {
  const { t } = useTranslation()
  const titleId = useId()
  const ref = useRef<HTMLDivElement>(null)
  // onClose thường là hàm inline: giữ trong ref để effect chỉ chạy khi mở (không cướp focus mỗi lần render).
  const closeRef = useRef(onClose)
  useEffect(() => {
    closeRef.current = onClose
  })

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    ref.current?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') closeRef.current()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      previous?.focus?.()
    }
  }, [])

  return (
    <div className="dialog-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div
        {...rest}
        ref={ref}
        className={`dialog ${narrow ? 'narrow' : ''} ${className ?? ''}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
      >
        <div className="dialog-head">
          <h2 id={titleId}>{title}</h2>
          <button className="ghost icon-only close" aria-label={t('common.close')} onClick={onClose}>
            ✕
          </button>
        </div>
        {children}
        {actions && <div className="dialog-actions">{actions}</div>}
      </div>
    </div>
  )
}

/** Hộp xác nhận thay cho window.confirm (hộp thoại hệ thống lạc tông giao diện). */
export function ConfirmDialog({
  title,
  message,
  confirmLabel,
  danger,
  onConfirm,
  onCancel,
}: {
  title: string
  message?: string
  confirmLabel: string
  danger?: boolean
  onConfirm: () => void
  onCancel: () => void
}) {
  const { t } = useTranslation()
  return (
    <Dialog
      narrow
      title={title}
      onClose={onCancel}
      actions={
        <>
          <button onClick={onCancel}>{t('common.cancel')}</button>
          <button className={danger ? 'danger solid' : 'primary'} onClick={onConfirm}>
            {confirmLabel}
          </button>
        </>
      }
    >
      {message && <p className="muted">{message}</p>}
    </Dialog>
  )
}
