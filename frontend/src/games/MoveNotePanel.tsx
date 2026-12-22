import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { MoveNote, NoteConfidence, NoteIntent } from '../api/types'
import { errorText } from '../lib/errors'

const INTENTS: NoteIntent[] = ['attack', 'defense', 'tactic', 'plan', 'development', 'prophylaxis', 'trade', 'time_pressure', 'other']
const CONFIDENCES: NoteConfidence[] = ['sure', 'unsure', 'guess']

/**
 * Ghi chú cho nước đang xem (chỉ nước của người dùng): mục đích, mức tự tin, suy nghĩ lúc đi.
 * Tạo lại cho mỗi nước (key = ply) để form luôn bắt đầu từ ghi chú đã lưu.
 */
export function MoveNotePanel({
  gameId,
  ply,
  note,
  onSaved,
}: {
  gameId: number
  ply: number
  note: MoveNote | undefined
  onSaved: (note: MoveNote | null) => void
}) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(note !== undefined)
  const [intent, setIntent] = useState<NoteIntent | null>(note?.intent ?? null)
  const [confidence, setConfidence] = useState<NoteConfidence | null>(note?.confidence ?? null)
  const [text, setText] = useState(note?.text ?? '')
  const [status, setStatus] = useState<'idle' | 'saving' | 'saved'>('idle')
  const [error, setError] = useState<string | null>(null)

  const dirty = intent !== (note?.intent ?? null) || confidence !== (note?.confidence ?? null) || text.trim() !== (note?.text ?? '')
  const empty = !intent && !confidence && !text.trim()

  const save = async () => {
    setError(null)
    setStatus('saving')
    try {
      if (empty) {
        if (note) await api.deleteMoveNote(gameId, ply)
        onSaved(null)
      } else {
        onSaved(await api.saveMoveNote(gameId, ply, { intent, confidence, text }))
      }
      setStatus('saved')
    } catch (e) {
      setError(errorText(t, e))
      setStatus('idle')
    }
  }

  if (!open) {
    return (
      <button className="note-add" onClick={() => setOpen(true)}>
        ✎ {t('notes.add')}
      </button>
    )
  }

  return (
    <section className="card move-note" aria-label={t('notes.title')}>
      <div className="section-head">
        <h3>✎ {t('notes.title')}</h3>
        {note && <span className="muted small">{t('notes.savedAt', { at: note.updated_at.slice(0, 16).replace('T', ' ') })}</span>}
      </div>
      <p className="muted small">{t('notes.intentLabel')}</p>
      <div className="chips" role="group" aria-label={t('notes.intentLabel')}>
        {INTENTS.map((i) => (
          <button key={i} className={`chip-btn ${intent === i ? 'active' : ''}`} aria-pressed={intent === i} onClick={() => setIntent(intent === i ? null : i)}>
            {t(`notes.intent.${i}`)}
          </button>
        ))}
      </div>
      <p className="muted small">{t('notes.confidenceLabel')}</p>
      <div className="chips" role="group" aria-label={t('notes.confidenceLabel')}>
        {CONFIDENCES.map((c) => (
          <button key={c} className={`chip-btn ${confidence === c ? 'active' : ''}`} aria-pressed={confidence === c} onClick={() => setConfidence(confidence === c ? null : c)}>
            {t(`notes.confidence.${c}`)}
          </button>
        ))}
      </div>
      <textarea
        value={text}
        maxLength={1000}
        rows={3}
        placeholder={t('notes.placeholder')}
        aria-label={t('notes.textLabel')}
        onChange={(e) => {
          setText(e.target.value)
          setStatus('idle')
        }}
      />
      <div className="note-actions">
        <button className="primary" disabled={!dirty || status === 'saving'} onClick={() => void save()}>
          {empty && note ? t('notes.delete') : t('notes.save')}
        </button>
        {status === 'saved' && !dirty && <span className="notice small">{t('notes.saved')}</span>}
        {error && <span className="error small">{error}</span>}
      </div>
    </section>
  )
}
