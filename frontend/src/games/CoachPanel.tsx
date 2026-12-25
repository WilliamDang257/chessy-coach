import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { ChatSettings, SessionNote, SuggestedQuestion } from '../api/types'
import { ChatPanel } from './ChatPanel'
import { renderChatPack } from '../lib/chatPack'
import { appLanguage, copyText } from '../lib/clipboard'
import { openClaude } from '../lib/desktop'
import { errorText } from '../lib/errors'
import { moveNumberLabel } from '../lib/game'

/**
 * Phiên hỏi đáp với Claude Desktop cho một ván (docs: Luồng 3): nút chép câu mở đầu, câu hỏi gợi ý từ game digest
 * (bấm: nhảy tới nước liên quan và chép câu hỏi) và ghi chú Claude đã lưu qua save_session_note.
 * Thêm chế độ không cần kết nối: chép/tải gói dữ liệu ván (GET /games/{id}/chat-pack) để dán vào chat AI bất kỳ;
 * nút "Hỏi trên claude.ai" chép câu mở đầu rồi mở cửa sổ claude.ai cạnh bàn cờ (bản desktop) hoặc tab mới (trình duyệt).
 */
export function CoachPanel({
  gameId,
  analyzed,
  ply = 0,
  moveLabel,
  onJump,
}: {
  gameId: number
  analyzed: boolean
  /** Nước đang xem (0 = thế đầu) và nhãn của nó, cho nút "Chép nước này cho AI". */
  ply?: number
  moveLabel?: string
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

  // Cách hỏi đáp chọn trong Cài đặt; chưa đọc được thì giữ cách mặc định (Claude Desktop).
  const [chat, setChat] = useState<ChatSettings | null>(null)
  useEffect(() => {
    let cancelled = false
    api.chatSettings().then(
      (s) => !cancelled && setChat(s),
      () => {},
    )
    return () => {
      cancelled = true
    }
  }, [])
  const mode = chat?.mode ?? 'desktop'

  // Chat trong app có thể vừa lưu ghi chú phiên.
  const reloadNotes = () => void api.notes(gameId).then(setNotes, () => {})

  const [pack, setPack] = useState<{ text: string; ok: boolean } | null>(null)
  const [busy, setBusy] = useState(false)

  const copy = async (text: string) => setCopied({ text, ok: await copyText(text) })

  // Gói dữ liệu cho chat AI: cả ván, hoặc một nước (atPly).
  const withPack = async (atPly: number | undefined, finish: (text: string) => Promise<string>) => {
    setBusy(true)
    try {
      const text = renderChatPack(t, await api.chatPack(gameId, lang, atPly))
      setPack({ text: await finish(text), ok: true })
    } catch (e) {
      setPack({ text: t('coach.packFailed', { error: errorText(t, e) }), ok: false })
    } finally {
      setBusy(false)
    }
  }
  const copyPack = (atPly?: number) =>
    withPack(atPly, async (text) =>
      (await copyText(text)) ? t('coach.packCopied', { chars: text.length }) : t('coach.packCopyFailed'),
    )
  // Claude trên claude.ai (máy đã kết nối thiết bị) tự lấy số liệu qua công cụ MCP: chỉ cần câu mở đầu.
  // Chép trước khi mở cửa sổ: cửa sổ mới lấy focus, clipboard có thể từ chối trang không còn focus.
  const [claudeOpened, setClaudeOpened] = useState<'window' | 'browser' | null>(null)
  const askOnClaude = async () => {
    await copy(t('coach.opener', { id: gameId }))
    setClaudeOpened(await openClaude())
  }
  const downloadPack = () =>
    withPack(undefined, async (text) => {
      const name = `chesscoach-game-${gameId}.md`
      const url = URL.createObjectURL(new Blob([text], { type: 'text/markdown;charset=utf-8' }))
      const a = document.createElement('a')
      a.href = url
      a.download = name
      a.click()
      URL.revokeObjectURL(url)
      return t('coach.packDownloaded', { name })
    })

  return (
    <section className="coach">
      {mode === 'in_app' && chat && (
        <ChatPanel
          gameId={gameId}
          analyzed={analyzed}
          ply={ply}
          settings={chat}
          questions={questions}
          onJump={onJump}
          onAnswered={reloadNotes}
        />
      )}
      {mode === 'none' && (
        <>
          <h3>{t('chat.title')}</h3>
          <p className="muted">{t('chat.off')}</p>
        </>
      )}
      {mode === 'desktop' && (
        <>
          <h3>{t('coach.title')}</h3>
          <button className="primary" onClick={() => void askOnClaude()}>
            {t('coach.askOnClaude')}
          </button>{' '}
          <button onClick={() => void copy(t('coach.opener', { id: gameId }))}>{t('coach.ask')}</button>{' '}
          <span className="muted">{t('coach.gameId', { id: gameId })}</span>
          {copied &&
            (copied.ok ? (
              <p className="muted">{t('coach.copied', { text: copied.text })}</p>
            ) : (
              <p className="notice">
                {t('coach.copyFailed')} <code>{copied.text}</code>
              </p>
            ))}
          {claudeOpened && (
            <p className="muted">{t(claudeOpened === 'window' ? 'coach.claudeWindowOpened' : 'coach.claudeTabOpened')}</p>
          )}
          <p className="muted">{t('coach.howTo')}</p>

          <h4>{t('coach.aiChatTitle')}</h4>
          <p className="muted">{t('coach.aiChatHint')}</p>
          <p className="pack-actions">
            <button disabled={busy} onClick={() => void copyPack()}>
              {t('coach.copyPack')}
            </button>
            <button disabled={busy} onClick={() => void downloadPack()}>
              {t('coach.downloadPack')}
            </button>
            {ply > 0 && (
              <button disabled={busy} onClick={() => void copyPack(ply)}>
                {t('coach.copyMovePack', { move: moveLabel ?? moveNumberLabel(ply) })}
              </button>
            )}
          </p>
          {pack && <p className={pack.ok ? 'muted' : 'notice'}>{pack.text}</p>}
        </>
      )}

      {mode === 'desktop' && questions.length > 0 && (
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
