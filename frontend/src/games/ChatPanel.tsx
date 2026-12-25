import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError, api } from '../api/client'
import type { ChatEvent, ChatSettings, GameChat, SuggestedQuestion } from '../api/types'
import { appLanguage } from '../lib/clipboard'
import { errorText } from '../lib/errors'
import { moveNumberLabel } from '../lib/game'
import { Markdown } from '../lib/Markdown'

const POLL_MS = 2000

/**
 * Chat trong app bằng API key riêng (backend/coach/chat.py). Câu trả lời chỉ hiện sau khi app kiểm tra xong nước đi và số
 * liệu, nên trong lúc chờ khung chat hiện từng bước. Rời trang giữa chừng thì backend vẫn trả lời tiếp; mở lại sẽ thấy.
 */
export function ChatPanel({
  gameId,
  analyzed,
  ply,
  settings,
  questions,
  onJump,
  onAnswered,
}: {
  gameId: number
  analyzed: boolean
  ply: number
  settings: ChatSettings
  questions: SuggestedQuestion[]
  onJump: (ply: number) => void
  onAnswered: () => void
}) {
  const { t, i18n } = useTranslation()
  const [chat, setChat] = useState<GameChat | null>(null)
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [text, setText] = useState('')
  const [pending, setPending] = useState<{ question: string; status: string } | null>(null)
  const [stopping, setStopping] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [mismatch, setMismatch] = useState<string[]>([])
  const [usage, setUsage] = useState(settings.usage)
  const [prompts, setPrompts] = useState<{ name: string; title: string; text: string }[]>([])
  const alive = useRef(true)
  const bottom = useRef<HTMLDivElement>(null)

  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  const load = useCallback(async () => {
    const data = await api.gameChat(gameId)
    if (!alive.current) return data
    setChat(data)
    return data
  }, [gameId])

  useEffect(() => {
    let timer: number | undefined
    let cancelled = false
    // Câu hỏi gửi từ lần mở trang trước vẫn đang chạy ở backend: hỏi lại định kỳ tới khi xong.
    const poll = async (first: boolean) => {
      const data = await load().catch(() => null)
      if (cancelled || !data) return
      if (first) setSessionId(data.running?.session_id ?? data.sessions[0]?.id ?? null)
      if (data.running) {
        setPending({ question: data.running.question, status: t('chat.thinking') })
        timer = window.setTimeout(() => void poll(false), POLL_MS)
      } else if (!first) {
        setPending(null)
      }
    }
    void poll(true)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [load, t])

  useEffect(() => {
    let cancelled = false
    api.chatPrompts(appLanguage(i18n.language)).then(
      (p) => !cancelled && setPrompts(p),
      () => {},
    )
    return () => {
      cancelled = true
    }
  }, [i18n.language])

  const session = chat?.sessions.find((s) => s.id === sessionId)
  const messages = session?.messages ?? []

  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: 'nearest' })
  }, [messages.length, pending])

  const ask = async (question: string, atPly = ply) => {
    if (!question.trim() || pending) return
    setError(null)
    setMismatch([])
    setStopping(false)
    setPending({ question, status: t('chat.thinking') })
    const status = (s: string) => setPending({ question, status: s })
    let failed: ChatEvent | null = null
    const onEvent = (e: ChatEvent) => {
      if (!alive.current) return
      if (e.type === 'thinking') status(t('chat.thinking'))
      else if (e.type === 'checking') status(t('chat.checking'))
      else if (e.type === 'tool') status(t('chat.tool', { name: e.name }))
      else if (e.type === 'error') failed = e
      else if (e.type === 'done') {
        setSessionId(e.session_id)
        setUsage(e.usage)
        setMismatch(e.unverified_items)
      }
    }
    try {
      await api.askChat(gameId, { text: question, session_id: session?.id, ply: atPly }, onEvent)
      const err = failed as { code: string; message: string } | null
      if (err) throw new ApiError(err.code, err.message, 200)
      await load()
      onAnswered()
    } catch (e) {
      if (!alive.current) return
      setError(errorText(t, e))
      setText((current) => current || question) // giữ câu hỏi để gửi lại
    } finally {
      if (alive.current) setPending(null)
    }
  }

  const send = () => {
    const question = text
    setText('')
    void ask(question)
  }

  const remove = async () => {
    if (!session || !window.confirm(t('chat.deleteConfirm'))) return
    try {
      await api.deleteChat(session.id)
      const data = await load()
      setSessionId(data.sessions[0]?.id ?? null)
    } catch (e) {
      setError(errorText(t, e))
    }
  }

  const hasKey = settings.has_key[settings.provider]
  const model = settings.models.find((m) => m.id === settings.model)?.label ?? settings.model
  const blocked = !hasKey || pending !== null
  const last = messages.length - 1

  return (
    <div className="chat">
      <div className="chat-head">
        <h3>{t('chat.title')}</h3>
        <span className="muted small">
          {model} · {t('chat.cost', { cost: usage.cost_usd.toFixed(3), limit: settings.monthly_limit_usd })}
        </span>
      </div>
      {!hasKey && <p className="notice">{t('chat.noKey')}</p>}
      {!analyzed && <p className="muted">{t('chat.needAnalysis')}</p>}

      {(messages.length > 0 || pending) && (
        <div className="chat-log" role="log" aria-label={t('chat.title')}>
          {messages.map((m, i) => (
            <div key={m.id} className={`chat-msg ${m.role}`}>
              <span className="muted small">{t(m.role === 'user' ? 'chat.you' : 'chat.coach')}</span>
              {m.role === 'user' ? <p>{m.content}</p> : <Markdown text={m.content} />}
              {m.verified === false && (
                <p className="error small">
                  {t('chat.unverified')}
                  {i === last && mismatch.length > 0 && ` ${t('chat.unverifiedItems', { items: mismatch.join(', ') })}`}
                </p>
              )}
            </div>
          ))}
          {pending && (
            <>
              <div className="chat-msg user">
                <span className="muted small">{t('chat.you')}</span>
                <p>{pending.question}</p>
              </div>
              <p className="muted" role="status">
                {pending.status}{' '}
                <button
                  disabled={stopping}
                  onClick={() => {
                    setStopping(true)
                    void api.stopChat().catch(() => {})
                  }}
                >
                  {t(stopping ? 'chat.stopping' : 'chat.stop')}
                </button>
              </p>
            </>
          )}
          <div ref={bottom} />
        </div>
      )}
      {error && <p className="error">{error}</p>}

      <form
        className="chat-form"
        onSubmit={(e) => {
          e.preventDefault()
          send()
        }}
      >
        <textarea
          rows={2}
          value={text}
          placeholder={t('chat.placeholder')}
          aria-label={t('chat.placeholder')}
          disabled={!hasKey}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              if (!blocked) send()
            }
          }}
        />
        <button className="primary" type="submit" disabled={blocked || !text.trim()}>
          {t('chat.send')}
        </button>
      </form>

      <p className="pack-actions">
        {prompts.map((p) => (
          <button key={p.name} disabled={blocked} onClick={() => void ask(p.text.replaceAll('{game_id}', String(gameId)))}>
            {p.title}
          </button>
        ))}
      </p>

      {questions.length > 0 && (
        <>
          <h4>{t('coach.questions')}</h4>
          <ul className="questions">
            {questions.map((q) => (
              <li key={q.id}>
                <button
                  className="link"
                  disabled={blocked}
                  onClick={() => {
                    if (q.ply !== null) onJump(q.ply)
                    void ask(q.text, q.ply ?? ply)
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

      {chat && chat.sessions.length > 0 && (
        <p className="pack-actions">
          <button disabled={pending !== null || !session} onClick={() => setSessionId(null)}>
            {t('chat.newChat')}
          </button>
          <select
            aria-label={t('chat.history')}
            value={sessionId ?? ''}
            disabled={pending !== null}
            onChange={(e) => {
              setMismatch([])
              setSessionId(e.target.value || null)
            }}
          >
            <option value="">{t('chat.newChat')}</option>
            {chat.sessions.map((s) => (
              <option key={s.id} value={s.id}>
                {s.messages[0].ts.slice(0, 10)} · {s.messages[0].content.slice(0, 40)}
              </option>
            ))}
          </select>
          {session && (
            <button disabled={pending !== null} onClick={() => void remove()}>
              {t('chat.deleteChat')}
            </button>
          )}
        </p>
      )}
    </div>
  )
}
