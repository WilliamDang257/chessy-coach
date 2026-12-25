import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import type { ChatMode, ChatProvider, ChatSettings } from '../api/types'
import { errorText } from '../lib/errors'

const MODES: ChatMode[] = ['desktop', 'in_app', 'none']
const PROVIDERS: ChatProvider[] = ['anthropic', 'openai', 'gemini']

/** Cài đặt > Hỏi đáp với AI: ba cách hỏi đáp; với chat trong app thì chọn hãng, model, API key và giới hạn chi phí. */
export function ChatSettingsSection() {
  const { t } = useTranslation()
  const [settings, setSettings] = useState<ChatSettings | null>(null)
  const [key, setKey] = useState('')
  const [limit, setLimit] = useState('')
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null)

  useEffect(() => {
    api.chatSettings().then(
      (s) => {
        setSettings(s)
        setLimit(String(s.monthly_limit_usd))
      },
      (e: unknown) => setMessage({ text: errorText(t, e), ok: false }),
    )
  }, [t])

  const run = async (action: () => Promise<ChatSettings>, done?: string) => {
    try {
      const s = await action()
      setSettings(s)
      setLimit(String(s.monthly_limit_usd))
      setMessage(done ? { text: done, ok: true } : null)
      return true
    } catch (e) {
      setMessage({ text: errorText(t, e), ok: false })
      return false
    }
  }
  const check = async () => {
    setMessage({ text: t('chatSettings.checking'), ok: true })
    try {
      await api.checkChatKey()
      setMessage({ text: t('chatSettings.keyOk'), ok: true })
    } catch (e) {
      setMessage({ text: errorText(t, e), ok: false })
    }
  }

  const amount = Number(limit)
  const validLimit = limit.trim() !== '' && amount >= 0 && amount <= 1000

  return (
    <section className="chat-settings">
      <h3>{t('chatSettings.title')}</h3>
      {settings && (
        <>
          <fieldset>
            <legend className="muted small">{t('chatSettings.mode')}</legend>
            {MODES.map((m) => (
              <label key={m}>
                <input
                  type="radio"
                  name="chat-mode"
                  checked={settings.mode === m}
                  onChange={() => void run(() => api.saveChatSettings({ mode: m }))}
                />{' '}
                {t(`chatSettings.modes.${m}`)}
              </label>
            ))}
          </fieldset>
          {settings.mode === 'in_app' && (
            <>
              <p className="muted small">{t('chatSettings.privacy')}</p>
              <label>
                {t('chatSettings.provider')}
                <select
                  value={settings.provider}
                  onChange={(e) => {
                    setKey('')
                    void run(() => api.saveChatSettings({ provider: e.target.value as ChatProvider }))
                  }}
                >
                  {PROVIDERS.map((p) => (
                    <option key={p} value={p}>
                      {t(`chatSettings.providers.${p}`)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {t('chatSettings.model')}
                <select
                  value={settings.model}
                  onChange={(e) => void run(() => api.saveChatSettings({ model: e.target.value }))}
                >
                  {settings.models
                    .filter((m) => m.provider === settings.provider)
                    .map((m) => (
                      <option key={m.id} value={m.id}>
                        {t('chatSettings.modelOption', { label: m.label, input: m.input, output: m.output })}
                      </option>
                    ))}
                </select>
              </label>
              {settings.has_key[settings.provider] ? (
                <p>
                  {t('chatSettings.keySaved')} <button onClick={() => void check()}>{t('chatSettings.keyCheck')}</button>{' '}
                  <button onClick={() => void run(() => api.saveChatKey(settings.provider, ''))}>
                    {t('chatSettings.keyRemove')}
                  </button>
                </p>
              ) : (
                <label>
                  {t('chatSettings.key')}
                  <span className="pack-actions">
                    <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} />
                    <button
                      disabled={!key.trim()}
                      onClick={() =>
                        void run(() => api.saveChatKey(settings.provider, key.trim())).then((ok) => ok && setKey(''))
                      }
                    >
                      {t('common.save')}
                    </button>
                  </span>
                </label>
              )}
              <p className="muted small">{t('chatSettings.keyHint')}</p>
              <label>
                {t('chatSettings.limit')}
                <span className="pack-actions">
                  <input type="number" min={0} max={1000} step={1} value={limit} onChange={(e) => setLimit(e.target.value)} />
                  <button
                    disabled={!validLimit || amount === settings.monthly_limit_usd}
                    onClick={() => void run(() => api.saveChatSettings({ monthly_limit_usd: amount }), t('common.saved'))}
                  >
                    {t('common.save')}
                  </button>
                </span>
              </label>
              <p className="muted small">
                {t('chatSettings.usage', { cost: settings.usage.cost_usd.toFixed(3), calls: settings.usage.calls })}{' '}
                {t('chatSettings.limitHint')}
              </p>
            </>
          )}
        </>
      )}
      {message && <p className={message.ok ? 'notice' : 'error'}>{message.text}</p>}
    </section>
  )
}
