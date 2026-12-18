import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { MindsetLabel, Mistake } from '../api/types'
import { errorText } from '../lib/errors'

export const MINDSET_LABELS: MindsetLabel[] = [
  'no_threat_check',
  'no_blunder_check',
  'no_cct',
  'rushed',
  'greedy',
  'no_plan',
  'let_go',
  'time_panic',
  'miscalculation',
]

type Verdict = 'confirm' | 'reject' | 'relabel' | null

/** Nhãn tư duy của một nước sai kèm nút “Đúng” / “Không đúng, thực ra tôi đã nghĩ…”. */
export function MindsetFeedback({ mistake }: { mistake: Mistake }) {
  const { t } = useTranslation()
  const [verdict, setVerdict] = useState<Verdict>(mistake.mindset_feedback ?? null)
  const [userLabel, setUserLabel] = useState<string>(mistake.mindset_user_label ?? '')
  const [note, setNote] = useState(mistake.mindset_user_note ?? '')
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  if (!mistake.mindset) return null

  const send = async (v: Verdict, label?: string) => {
    try {
      const out = await api.mindsetFeedback(mistake.id, { verdict: v, label: label || null, note: note || null })
      setVerdict(out.mindset_feedback)
      setUserLabel(out.mindset_user_label ?? '')
      setEditing(false)
      setError(null)
    } catch (e) {
      setError(errorText(t, e))
    }
  }

  return (
    <div className="mindset">
      {t('mindset.hint', { text: t(`mindset.${mistake.mindset}`) })}
      {mistake.mindset_confidence === 'medium' && <span className="muted"> {t('mindset.unsure')}</span>}
      <div className="small">
        {verdict === 'confirm' && <span className="ok">{t('mindset.confirmed')} </span>}
        {verdict === 'reject' && <span className="muted">{t('mindset.rejected')} </span>}
        {verdict === 'relabel' && userLabel && (
          <span className="muted">{t('mindset.relabelled', { label: t(`mindsetName.${userLabel}`) })} </span>
        )}
        {!editing && (
          <>
            {verdict !== 'confirm' && (
              <button className="link" onClick={() => void send('confirm')}>{t('mindset.yes')}</button>
            )}{' '}
            <button className="link" onClick={() => setEditing(true)}>{t('mindset.no')}</button>
            {verdict && (
              <>
                {' '}<button className="link" onClick={() => void send(null)}>{t('mindset.clear')}</button>
              </>
            )}
          </>
        )}
      </div>
      {editing && (
        <div className="mindset-edit">
          <label>
            {t('mindset.actually')}{' '}
            <select value={userLabel} onChange={(e) => setUserLabel(e.target.value)}>
              <option value="">{t('mindset.noneOfThese')}</option>
              {MINDSET_LABELS.filter((l) => l !== mistake.mindset).map((l) => (
                <option key={l} value={l}>{t(`mindsetName.${l}`)}</option>
              ))}
            </select>
          </label>
          <textarea
            aria-label={t('mindset.note')}
            placeholder={t('mindset.note')}
            maxLength={500}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          <button onClick={() => void send(userLabel ? 'relabel' : 'reject', userLabel)}>{t('common.save')}</button>{' '}
          <button className="link" onClick={() => setEditing(false)}>{t('common.cancel')}</button>
        </div>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  )
}
