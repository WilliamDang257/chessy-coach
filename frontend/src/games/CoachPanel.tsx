import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { SessionNote, SuggestedQuestion } from '../api/types'
import { appLanguage, copyText } from '../lib/clipboard'
import { moveNumberLabel } from '../lib/game'

/**
 * Phiên hỏi đáp với Claude Desktop cho một ván (docs: Luồng 3): nút chép câu mở đầu, câu hỏi gợi ý từ game digest
 * (bấm: nhảy tới nước liên quan và chép câu hỏi) và ghi chú Claude đã lưu qua save_session_note.
 */
export function CoachPanel({
  gameId,
  analyzed,
  onJump,
}: {
  gameId: number
  analyzed: boolean
  onJump: (ply: number) => void
}) {
  const { t, i18n } = useTranslation()
  const lang = appLanguage(i18n.language)
  const [questions, setQuestions] = useState<SuggestedQuestion[]>([])
  const [notes, setNotes] = useState<SessionNote[]>([])
  const [copied, setCopied] = useState<{ text: string; ok: boolean } | null>(null)

  useEffect(() => {
    let cancelled = false
    if (analyzed) {
      api.digest(gameId, lang).then(
        (d) => !cancelled && setQuestions(d.suggested_questions),
        () => {},
      )
    }
    api.notes(gameId).then(
      (n) => !cancelled && setNotes(n),
      () => {},
    )
    return () => {
      cancelled = true
    }
  }, [gameId, lang, analyzed])

  const copy = async (text: string) => setCopied({ text, ok: await copyText(text) })

  return (
    <section className="coach">
      <h3>{t('coach.title')}</h3>
      <button className="primary" onClick={() => void copy(t('coach.opener', { id: gameId }))}>
        {t('coach.ask')}
      </button>
      {copied &&
        (copied.ok ? (
          <p className="muted">{t('coach.copied', { text: copied.text })}</p>
        ) : (
          <p className="notice">
            {t('coach.copyFailed')} <code>{copied.text}</code>
          </p>
        ))}
      <p className="muted">{t('coach.howTo')}</p>

      {questions.length > 0 && (
        <>
          <h4>{t('coach.questions')}</h4>
          <ul className="questions">
            {questions.map((q) => (
              <li key={q.id}>
                <button
                  className="link"
                  onClick={() => {
                    if (q.ply !== null) onJump(q.ply)
                    void copy(q.text)
                  }}
                >
                  {q.ply !== null && <span className="num">{moveNumberLabel(q.ply)} </span>}
                  {q.text}
                </button>
              </li>
            ))}
          </ul>
        </>
      )}

      {notes.length > 0 && (
        <>
          <h4>{t('coach.notes')}</h4>
          {notes.map((n) => (
            <div key={n.id} className="session-note">
              <p className="muted">{n.created_at.slice(0, 16).replace('T', ' ')}</p>
              <p>{n.summary}</p>
              {n.lessons.length > 0 && (
                <ul>
                  {n.lessons.map((l, i) => (
                    <li key={i}>{l}</li>
                  ))}
                </ul>
              )}
              {n.review_plies.length > 0 && (
                <p>
                  {t('coach.review')}{' '}
                  {n.review_plies.map((p) => (
                    <button key={p} className="link" onClick={() => onJump(p)}>
                      {moveNumberLabel(p)}
                    </button>
                  ))}
                </p>
              )}
            </div>
          ))}
        </>
      )}
    </section>
  )
}
